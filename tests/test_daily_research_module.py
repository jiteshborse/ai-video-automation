"""Tests for the daily content research, 60-70w storyboard, and content_history.db module."""

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.config import CATEGORIES
from studio.creative import generate_daily_concept
from studio.history import HistoryStore
from studio.models import validate_production_json


def test_three_different_concepts_and_validation(tmp_path: Path):
    db_path = tmp_path / "content_history.db"
    db = HistoryStore(db_path)
    out_root = tmp_path / "output"
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    target_categories = ["Strange History", "Science Explained", "Survival Scenarios"]
    packages = []

    for cat in target_categories:
        pkg = generate_daily_concept(
            history=db,
            category=cat,
            output_root=out_root,
            record=True,
            save_files=True,
        )
        packages.append(pkg)

        # 1. Category & word/duration rules
        assert pkg.category == cat
        assert 58 <= pkg.word_count <= 72, f"{pkg.concept_id} word_count={pkg.word_count}"
        assert 25.0 <= pkg.target_duration_s <= 30.0
        total_scene_dur = round(sum(s.scene_duration for s in pkg.storyboard), 2)
        assert 25.0 <= total_scene_dur <= 30.0

        # 2. Research sources saved with https:// URLs
        assert len(pkg.research_sources) >= 1
        assert all(src.url.startswith("https://") for src in pkg.research_sources)

        # 3. Storyboard fields complete on every scene
        for scene in pkg.storyboard:
            assert scene.narration
            assert scene.scene_duration > 0
            assert scene.visual_description
            assert scene.character_actions
            assert scene.camera_movements
            assert scene.sound_effects
            assert scene.background_music_instructions

        # 4. Metadata complete
        assert "#Shorts" in pkg.metadata.youtube_title
        assert len(pkg.metadata.youtube_description) > 20
        assert len(pkg.metadata.youtube_tags) >= 3
        assert len(pkg.metadata.instagram_caption) > 20

        # 5. Saved in separate dated folder + validated JSON round-trip
        folder = Path(pkg.dated_folder)
        assert folder.parent.name == today_str
        assert (folder / "concept_package.json").exists()
        assert (folder / "research.json").exists()
        assert (folder / "storyboard.json").exists()
        assert (folder / "metadata.json").exists()
        assert (folder / "script.md").exists()

        revalidated = validate_production_json(folder / "concept_package.json")
        assert revalidated.concept_id == pkg.concept_id

    # Verify all 3 concepts are completely distinct
    assert len({p.topic_slug for p in packages}) == 3
    assert len({p.concept_title for p in packages}) == 3
    assert len({p.dated_folder for p in packages}) == 3

    # Verify SQLite content_history.db schema and persisted rows
    with sqlite3.connect(db_path) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(content_history)").fetchall()}
        required_cols = {
            "concept_id",
            "concept_title",
            "category",
            "research_sources",
            "script",
            "creation_date",
            "production_status",
            "publishing_status",
        }
        assert required_cols.issubset(cols)
        rows = conn.execute("SELECT concept_id, category, production_status, publishing_status FROM content_history").fetchall()
        assert len(rows) == 3

    # Verify near-duplicate & superficial variation rejection
    first = packages[0]
    is_dup_slug, _ = db.check_duplicate(first.topic_slug, "Totally Different Title", "Unrelated text here.")
    assert is_dup_slug is True

    is_dup_title, _ = db.check_duplicate(
        "new-slug-variation",
        first.concept_title + "!",
        "Different filler wording without overlap.",
    )
    assert is_dup_title is True

    is_dup_url, _ = db.check_duplicate(
        "another-new-slug",
        "Another Title",
        "Fresh filler sentence.",
        source_urls=[first.research_sources[0].url],
    )
    assert is_dup_url is True

    # Verify strict JSON validator rejects invalid package before video engine
    bad_json = json.loads((Path(first.dated_folder) / "concept_package.json").read_text(encoding="utf-8"))
    bad_json["category"] = "Invalid Category"
    with pytest.raises(ValidationError):
        validate_production_json(bad_json)


def test_all_five_categories_defined():
    assert set(CATEGORIES) == {
        "Strange History",
        "Science Explained",
        "Mysteries",
        "Business Stories",
        "Survival Scenarios",
    }
