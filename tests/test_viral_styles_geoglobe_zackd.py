"""Tests for GeoGlobe Map 3D & ZackD X-Ray 3D viral hybrid concepts and renders."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.audio import mix_audio_track
from studio.captions import save_caption_artifacts
from studio.creative import generate_daily_concept
from studio.history import HistoryStore
from studio.topics import TOPIC_BLUEPRINTS
from studio.video import render_video, verify_production_completeness
from studio.voiceover import generate_voiceover


def test_all_16_blueprints_within_word_budget():
    assert len(TOPIC_BLUEPRINTS) >= 16
    for bp in TOPIC_BLUEPRINTS:
        wc = len(" ".join(b[1] for b in bp["beats"]).split())
        assert 58 <= wc <= 72, f"{bp['topic_slug']} has {wc} words (expected 58-72)"


def test_geoglobe_and_zackd_renders(tmp_path: Path):
    db = HistoryStore(tmp_path / "content_history.db")
    out_root = tmp_path / "output"

    for style, slug_hint in [
        ("GeoGlobe Map 3D", "point-nemo-spacecraft-graveyard"),
        ("ZackD X-Ray 3D", "sleep-deprivation-72h-brain"),
    ]:
        pkg = generate_daily_concept(
            history=db,
            topic_hint=slug_hint,
            style=style,
            output_root=out_root,
            record=True,
            save_files=True,
        )
        assert pkg.visual_style == style
        prod_dir = Path(pkg.dated_folder)
        timing = generate_voiceover(pkg, prod_dir)
        chunks_path, _ = save_caption_artifacts(timing, prod_dir)
        mixed = mix_audio_track(
            prod_dir / "vo.wav",
            pkg.storyboard,
            pkg.music_mood,
            float(timing["duration_s"]),
            prod_dir / "mixed_audio.m4a",
            timing_payload=timing,
        )
        out_mp4 = prod_dir / "preview_short.mp4"
        info = render_video(
            pkg,
            timing,
            chunks_path,
            mixed,
            out_mp4,
            make_sheet=True,
            preview=True,
        )
        assert info["validation"]["valid"] is True
        assert info["visual_style"] == style
        comp = verify_production_completeness(prod_dir, preview=True)
        assert comp["complete"] is True
