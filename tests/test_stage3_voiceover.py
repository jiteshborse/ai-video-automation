"""Stage 3 Gate: verify Kokoro TTS + faster-whisper word alignment + 25-30s targeting."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.captions import save_caption_artifacts
from studio.creative import generate_unique_concept
from studio.history import HistoryStore
from studio.voiceover import generate_voiceover


def test_kokoro_and_whisper_pipeline(tmp_path: Path):
    db = HistoryStore(tmp_path / "content_history.db")
    concept = generate_unique_concept(history=db, topic_hint="gps-einstein-relativity", record=True)
    out_dir = tmp_path / "vo_out"

    timing = generate_voiceover(concept, out_dir)
    assert (out_dir / "vo.wav").exists()
    assert (out_dir / "vo.mp3").exists()
    assert (out_dir / "vo_timing.json").exists()

    dur = timing["duration_s"]
    assert 25.0 <= dur <= 30.0, f"Duration {dur}s outside 25-30s target"
    assert timing["alignment_mode"] == "whisper", f"Expected whisper alignment, got {timing['alignment_mode']}"
    assert timing["whisper_words_detected"] >= 20

    prev_t = 0.0
    for line in timing["lines"]:
        assert line["start"] >= prev_t - 0.01
        assert line["end"] > line["start"]
        for word, ws, we in line["words"]:
            assert we > ws
            prev_t = we

    chunks_path, ass_path = save_caption_artifacts(timing, out_dir)
    assert chunks_path.exists()
    assert ass_path.exists()
