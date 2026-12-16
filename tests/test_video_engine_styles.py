"""Tests for all three 2.5D visual styles, preview mode, and strict MP4 validation."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.audio import mix_audio_track
from studio.captions import save_caption_artifacts
from studio.config import CONFIG
from studio.creative import generate_daily_concept
from studio.history import HistoryStore
from studio.video import render_video, validate_rendered_video
from studio.voiceover import generate_voiceover


def test_mp4_validator_rejects_bad_resolution(tmp_path: Path):
    bad_mp4 = tmp_path / "bad.mp4"
    subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x480:rate=30:duration=26",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono",
            "-t",
            "26",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            str(bad_mp4),
        ],
        check=True,
    )
    with pytest.raises(RuntimeError, match="1080x1920"):
        validate_rendered_video(bad_mp4, preview=False)


def test_preview_mode_and_style_selection(tmp_path: Path):
    db = HistoryStore(tmp_path / "content_history.db")
    pkg = generate_daily_concept(
        history=db,
        category="Mysteries",
        topic_hint="voynich-manuscript-cipher",
        style="Night File 3D",
        output_root=tmp_path / "out",
        record=True,
        save_files=True,
    )
    assert pkg.visual_style == "Night File 3D"
    assert 5 <= len(pkg.storyboard) <= 7

    work = tmp_path / "preview_work"
    timing = generate_voiceover(pkg, work)
    chunks_path, _ = save_caption_artifacts(timing, work)
    mixed = mix_audio_track(
        vo_wav=work / "vo.wav",
        scenes=pkg.storyboard,
        music_mood=pkg.music_mood,
        duration_s=float(timing["duration_s"]),
        out_audio_path=work / "mixed.m4a",
        timing_payload=timing,
    )
    prev_mp4 = work / "preview.mp4"
    info = render_video(
        concept=pkg,
        timing_payload=timing,
        captions_chunks_path=chunks_path,
        mixed_audio_path=mixed,
        out_mp4_path=prev_mp4,
        make_sheet=True,
        preview=True,
    )
    assert info["validation"]["valid"] is True
    assert info["validation"]["width"] == 540
    assert info["validation"]["height"] == 960
    assert info["validation"]["fps"] == 15.0
    assert 25.0 <= info["validation"]["duration_s"] <= 30.0
