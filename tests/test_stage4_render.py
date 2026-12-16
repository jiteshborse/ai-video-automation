"""Stage 4 Gate: verify procedural audio mix, 1080x1920 render, MP4 streams, and sheet."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.audio import mix_audio_track
from studio.captions import save_caption_artifacts
from studio.creative import generate_unique_concept
from studio.history import HistoryStore
from studio.video import probe_video, render_video
from studio.voiceover import generate_voiceover


def test_full_audio_and_mp4_render(tmp_path: Path):
    db = HistoryStore(tmp_path / "content_history.db")
    concept = generate_unique_concept(history=db, topic_hint="anglo-zanzibar", record=True)
    out_dir = tmp_path / "render_out"

    timing = generate_voiceover(concept, out_dir)
    chunks_path, ass_path = save_caption_artifacts(timing, out_dir)
    assert ass_path.exists()

    mixed_audio = mix_audio_track(
        vo_wav=out_dir / "vo.wav",
        scenes=concept.scenes,
        music_mood=concept.music_mood,
        duration_s=float(timing["duration_s"]),
        out_audio_path=out_dir / "mixed_audio.m4a",
        timing_payload=timing,
    )
    assert mixed_audio.exists() and mixed_audio.stat().st_size > 10_000

    out_mp4 = out_dir / "test_short.mp4"
    info = render_video(
        concept=concept,
        timing_payload=timing,
        captions_chunks_path=chunks_path,
        mixed_audio_path=mixed_audio,
        out_mp4_path=out_mp4,
        make_sheet=True,
    )

    assert out_mp4.exists() and out_mp4.stat().st_size > 100_000
    assert Path(info["thumbnail_path"]).exists()
    assert Path(info["sheet_path"]).exists()

    probe = probe_video(out_mp4)
    v_streams = [s for s in probe["streams"] if s["codec_type"] == "video"]
    a_streams = [s for s in probe["streams"] if s["codec_type"] == "audio"]
    assert len(v_streams) == 1
    assert len(a_streams) == 1
    assert int(v_streams[0]["width"]) == 1080
    assert int(v_streams[0]["height"]) == 1920
    dur = float(probe["format"]["duration"])
    assert 25.0 <= dur <= 30.0, f"Rendered MP4 duration {dur}s outside 25-30s target"
    (out_dir / "probe.json").write_text(json.dumps(probe, indent=2), encoding="utf-8")
