"""Comprehensive verification of the local audio production & karaoke subtitle pipeline."""

import json
import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.audio import (
    ensure_sfx_library,
    measure_audio_levels,
    mix_audio_track,
    plan_sfx_cues,
)
from studio.captions import (
    BRIGHT_YELLOW_ASS_BGR,
    BRIGHT_YELLOW_HEX,
    save_caption_artifacts,
)
from studio.creative import generate_daily_concept
from studio.history import HistoryStore
from studio.voiceover import generate_voiceover


def test_complete_voice_subtitle_and_audio_pipeline(tmp_path: Path):
    db = HistoryStore(tmp_path / "content_history.db")
    pkg = generate_daily_concept(
        history=db,
        category="Science Explained",
        topic_hint="gps-einstein-relativity",
        output_root=tmp_path / "out",
        record=True,
        save_files=True,
    )
    assert pkg.voice == "am_michael"
    prod_dir = tmp_path / "audio_test"

    # 1. Kokoro WAV narration (configurable speed) + sequential Whisper alignment
    timing = generate_voiceover(pkg, prod_dir, voice="am_michael", speed=1.08)
    vo_wav = prod_dir / "vo.wav"
    assert vo_wav.exists()

    info = sf.info(str(vo_wav))
    assert info.samplerate == 24000
    assert info.subtype == "PCM_16"
    assert 25.0 <= info.duration <= 30.0

    assert timing["voice"] == "am_michael"
    assert timing["sequential_model_loading"] is True
    assert timing["alignment_mode"] == "whisper"
    assert len(timing["whisper_transcript"]) > 40
    assert timing["whisper_words_detected"] >= 30

    # Verify word-level timestamps are strictly monotonic
    last_t = 0.0
    for line in timing["lines"]:
        for _, ws, we in line["words"]:
            assert ws >= last_t - 0.01
            assert we > ws
            last_t = we

    # 2. Karaoke subtitles & platform safe-zone checks
    chunks_path, ass_path = save_caption_artifacts(timing, prod_dir)
    cap_data = json.loads(chunks_path.read_text(encoding="utf-8"))
    assert cap_data["style"]["active_color"] == BRIGHT_YELLOW_HEX
    assert cap_data["style"]["base_color"] == "#FFFFFF"
    assert cap_data["style"]["outline_color"] == "#000000"
    sz = cap_data["style"]["safe_zone"]
    assert sz["margin_right_px"] >= 170
    assert sz["margin_bottom_px"] >= 550
    assert len(cap_data["chunks"]) >= 12

    ass_text = ass_path.read_text(encoding="utf-8")
    assert BRIGHT_YELLOW_ASS_BGR in ass_text
    assert "&H00FFFFFF" in ass_text
    assert "&H00000000" in ass_text

    # 3. SFX library (pops, dings, whooshes, impacts) + synced cues + ducking + anti-clipping
    sfx_lib = ensure_sfx_library()
    for required_sfx in ("pop", "ding", "whoosh", "impact"):
        assert sfx_lib[required_sfx].exists()

    cues = plan_sfx_cues(pkg.storyboard, timing_payload=timing)
    sources = {c["source"] for c in cues}
    assert "scene_transition" in sources
    assert any(s.startswith("narration:") for s in sources)

    mixed_m4a = mix_audio_track(
        vo_wav=vo_wav,
        scenes=pkg.storyboard,
        music_mood=pkg.music_mood,
        duration_s=float(timing["duration_s"]),
        out_audio_path=prod_dir / "mixed_audio.m4a",
        timing_payload=timing,
    )
    assert mixed_m4a.exists() and mixed_m4a.stat().st_size > 20_000

    # Ensure separate narration WAV is untouched and final mix has zero clipping
    vo_levels = measure_audio_levels(vo_wav)
    mix_levels = measure_audio_levels(mixed_m4a)
    assert vo_levels["max_volume_db"] <= -0.5, f"VO clipping risk: {vo_levels}"
    assert mix_levels["max_volume_db"] <= -0.5, f"Mix clipping risk: {mix_levels}"
    assert -30.0 <= mix_levels["mean_volume_db"] <= -10.0
