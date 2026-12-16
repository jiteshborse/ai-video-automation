"""Validated Pydantic v2 schemas for research, storyboards, metadata, and rendering."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from studio.config import CATEGORIES

CategoryType = Literal[
    "Strange History",
    "Science Explained",
    "Mysteries",
    "Business Stories",
    "Survival Scenarios",
]

VisualStyle = Literal[
    "Tall Tale 3D",
    "Deep Dive 3D",
    "Night File 3D",
    "GeoGlobe Map 3D",
    "ZackD X-Ray 3D",
]

VisualTemplate = Literal[
    "pulse_orbit",
    "split_compare",
    "timeline_counter",
    "network_nodes",
    "bar_race",
    "wave_signal",
    "spotlight_quote",
    "geo_map_route",
    "xray_cutaway",
]

CameraMotion = Literal[
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "dolly_push",
    "impact_shake",
]

TransitionType = Literal[
    "cut",
    "crossfade",
    "zoom_through",
    "wipe_up",
    "flash",
]

SfxCue = Literal["none", "whoosh", "pop", "ding", "riser", "impact", "chime"]


class ColorPalette(BaseModel):
    bg: str
    surface: str
    primary: str
    secondary: str
    text: str = "#F8FAFC"


class ResearchSource(BaseModel):
    title: str = Field(..., min_length=2)
    url: str = Field(..., min_length=10)
    publisher: str = Field(..., min_length=2)
    summary: str = Field(..., min_length=20)
    verified: bool = False
    http_status: int | None = None
    fetched_at: str = ""

    @field_validator("url")
    @classmethod
    def _validate_url(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError(f"Research source URL must use https:// (got {v!r})")
        return v


class StoryboardScene(BaseModel):
    beat_index: int = Field(..., ge=0)
    role: Literal["hook", "setup", "mechanism", "twist", "payoff"]
    narration: str = Field(..., min_length=5)
    scene_duration: float = Field(..., ge=2.0, le=9.0)
    visual_description: str = Field(..., min_length=10)
    character_actions: str = Field(..., min_length=5)
    camera_movements: str = Field(..., min_length=5)
    sound_effects: str = Field(..., min_length=3)
    background_music_instructions: str = Field(..., min_length=8)

    # Renderer-aligned fields for web_scenes/ & audio.py
    visual_template: VisualTemplate
    headline: str = Field(..., min_length=2, max_length=36)
    sublabel: str = ""
    metric_from: float = 0.0
    metric_to: float = 100.0
    metric_unit: str = ""
    accent_color: str = "#38BDF8"
    camera_motion: CameraMotion = "zoom_in"
    transition: TransitionType = "crossfade"
    sfx_cue: SfxCue = "whoosh"
    start_s: float = 0.0
    end_s: float = 0.0

    @property
    def narration_line(self) -> str:
        """Backwards-compatible alias for renderer/voiceover."""
        return self.narration


class MetadataBundle(BaseModel):
    youtube_title: str = Field(..., min_length=5, max_length=100)
    youtube_description: str = Field(..., min_length=20)
    youtube_tags: list[str] = Field(..., min_length=3)
    instagram_caption: str = Field(..., min_length=20, max_length=2200)
    hashtags: list[str] = Field(..., min_length=4)


class ProductionPackage(BaseModel):
    concept_id: str = Field(..., min_length=4)
    topic_slug: str = Field(..., min_length=3)
    concept_title: str = Field(..., min_length=5, max_length=120)
    category: CategoryType
    creation_date: str
    dated_folder: str = ""
    research_sources: list[ResearchSource] = Field(..., min_length=1)
    research_notes: list[str] = Field(..., min_length=2)
    script: str = Field(..., min_length=40)
    script_lines: list[str] = Field(..., min_length=5, max_length=8)
    word_count: int = Field(..., ge=58, le=72)
    target_duration_s: float = Field(..., ge=25.0, le=30.0)
    voice: str = "am_michael"
    speed: float = 1.12
    visual_style: VisualStyle = "Tall Tale 3D"
    music_mood: Literal["ambient_cosmos", "kinetic_pulse", "tension_drop"] = "kinetic_pulse"
    background_music_instructions: str = Field(..., min_length=10)
    palette: ColorPalette
    storyboard: list[StoryboardScene] = Field(..., min_length=5, max_length=7)
    metadata: MetadataBundle
    production_status: str = "script_ready"
    publishing_status: str = "unpublished"
    fingerprint: str = Field(..., min_length=16)

    @property
    def title(self) -> str:
        return self.concept_title

    @property
    def pillar(self) -> str:
        return self.category

    @property
    def hook_line(self) -> str:
        return self.script_lines[0]

    @property
    def scenes(self) -> list[StoryboardScene]:
        return self.storyboard

    @property
    def estimated_duration_s(self) -> float:
        return self.target_duration_s

    @model_validator(mode="after")
    def _validate_consistency(self) -> "ProductionPackage":
        if self.category not in CATEGORIES:
            raise ValueError(f"Invalid category: {self.category}")
        actual_words = len(" ".join(self.script_lines).split())
        if abs(actual_words - self.word_count) > 2:
            raise ValueError(f"word_count mismatch: declared {self.word_count}, actual {actual_words}")
        if not (58 <= actual_words <= 72):
            raise ValueError(f"Spoken word count {actual_words} outside ~60-70 target range (58-72 allowed).")
        total_scene_dur = round(sum(s.scene_duration for s in self.storyboard), 2)
        if not (25.0 <= total_scene_dur <= 30.0):
            raise ValueError(f"Total storyboard duration {total_scene_dur}s outside 25-30s range.")
        if len(self.storyboard) != len(self.script_lines):
            raise ValueError("Storyboard scenes count must match script_lines count.")
        return self


# Backwards-compatible aliases
SceneDirective = StoryboardScene
VideoConcept = ProductionPackage


def validate_production_json(source: str | Path | dict) -> ProductionPackage:
    """Strictly validate a production JSON file, string, or dict before passing to video engine."""
    if isinstance(source, Path):
        return ProductionPackage.model_validate_json(source.read_text(encoding="utf-8"))
    if isinstance(source, str):
        p = Path(source)
        if p.exists() and p.is_file():
            return ProductionPackage.model_validate_json(p.read_text(encoding="utf-8"))
        return ProductionPackage.model_validate_json(source)
    return ProductionPackage.model_validate(source)
