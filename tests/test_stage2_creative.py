"""Stage 2 Gate: verify 5 categories, 60-70w scripts, metadata, and content_history.db dedup."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.config import CATEGORIES
from studio.creative import generate_daily_concept
from studio.history import HistoryStore


def test_unique_concepts_and_history_dedup(tmp_path: Path):
    db = HistoryStore(tmp_path / "content_history.db")
    slugs = set()
    fps = set()

    # Generate across all 16 curated blueprints + 1 dynamic Wikipedia/fallback synthesis
    for i in range(17):
        c = generate_daily_concept(
            history=db,
            output_root=tmp_path / "out",
            record=True,
            save_files=True,
        )
        assert c.category in CATEGORIES
        assert c.topic_slug not in slugs, f"Duplicate slug at iteration {i}: {c.topic_slug}"
        assert c.fingerprint not in fps, f"Duplicate fingerprint at iteration {i}"
        slugs.add(c.topic_slug)
        fps.add(c.fingerprint)

        assert len(c.storyboard) == 6
        assert 55 <= c.word_count <= 78, f"Unexpected word count {c.word_count} for {c.topic_slug}"
        assert 25.0 <= c.target_duration_s <= 30.0
        assert len(c.metadata.youtube_title) <= 100
        assert "#Shorts" in c.metadata.youtube_title
        assert len(c.metadata.hashtags) >= 4
        assert len(c.metadata.instagram_caption) > 20
        assert (Path(c.dated_folder) / "concept_package.json").exists()

    assert len(db.list_recent(limit=25)) == 17

    is_dup, reason = db.check_duplicate(
        "gps-einstein-relativity",
        "How Einstein's Relativity Keeps GPS Accurate",
        "Without Einstein's relativity, your phone's GPS would drift eleven kilometers every day.",
    )
    assert is_dup is True
    assert reason is not None
