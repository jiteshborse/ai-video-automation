"""Typed Pydantic v2 schemas for Mode B: Cinematic 3D Animation pipeline."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

CharacterArchetype = Literal[
    "cinematic_stylized",
    "stickman_3d",
    "voxel_pixel",
    "glb_custom",
]

EnvironmentSetting = Literal[
    "ocean_storm",
    "medical_lab",
    "factory_machine",
    "neon_city",
    "medieval_courtyard",
    "orbital_space",
    "dramatic_stage",
]

CameraShotType = Literal[
    "establishing_wide",
    "medium_shot",
    "close_up",
    "over_shoulder",
    "low_angle_hero",
    "high_angle_diorama",
    "macro_cutaway",
]

CameraMovementType = Literal[
    "dolly_in",
    "dolly_out",
    "orbit_left",
    "orbit_right",
    "crane_up",
    "crane_down",
    "truck_left",
    "truck_right",
    "whip_pan",
    "handheld_tension",
    "push_in",
    "static_locked",
]

CharacterActionType = Literal[
    "idle_breathe",
    "walk",
    "run",
    "point",
    "inspect",
    "react_shock",
    "build_operate",
    "sit",
    "look_around",
]


class PropSpec(BaseModel):
    prop_id: str
    name: str
    geometry: Literal["box", "cylinder", "sphere", "gear", "ship_hull", "beacon", "console", "arch"]
    color: str
    metalness: float = 0.25
    roughness: float = 0.55
    position: list[float] = Field(default_factory=lambda: [0.0, 0.5, 0.0])
    scale: list[float] = Field(default_factory=lambda: [1.0, 1.0, 1.0])
    spin_speed: float = 0.0


class CharacterSpec(BaseModel):
    character_id: str
    name: str
    role: str
    archetype: CharacterArchetype = "cinematic_stylized"
    height_m: float = 1.75
    skin_color: str = "#FCD5B5"
    outfit_primary: str = "#38BDF8"
    outfit_secondary: str = "#0F172A"
    hair_color: str = "#1E293B"
    accessory: Literal["none", "hard_hat", "captain_hat", "glasses", "xray_core", "visor"] = "none"
    pbr_roughness: float = 0.48
    pbr_metalness: float = 0.12
    glb_path: str = ""


class EnvironmentSpec(BaseModel):
    environment_id: str
    name: str
    setting_type: EnvironmentSetting = "dramatic_stage"
    sky_top: str = "#070B16"
    sky_horizon: str = "#1A2B45"
    ground_color: str = "#111827"
    fog_color: str = "#0B1324"
    fog_density: float = 0.032
    hdri_preset: Literal["studio", "golden_hour", "midnight_noir", "clinical_lab", "ocean_dusk"] = "studio"
    props: list[PropSpec] = Field(default_factory=list)


class CameraMove(BaseModel):
    shot_type: CameraShotType = "medium_shot"
    movement: CameraMovementType = "dolly_in"
    fov: float = 44.0
    start_pos: list[float] = Field(default_factory=lambda: [0.0, 2.2, 6.2])
    end_pos: list[float] = Field(default_factory=lambda: [0.3, 1.9, 4.4])
    look_at: list[float] = Field(default_factory=lambda: [0.0, 1.35, 0.0])


class LightingSpec(BaseModel):
    mood: str = "dramatic_rim"
    key_color: str = "#FFF4E0"
    key_intensity: float = 2.4
    fill_color: str = "#38BDF8"
    fill_intensity: float = 0.85
    rim_color: str = "#F59E0B"
    rim_intensity: float = 1.8
    ambient_intensity: float = 0.55


class CharacterBeatPlacement(BaseModel):
    character_id: str
    action: CharacterActionType = "idle_breathe"
    position: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    yaw_deg: float = 0.0


class SceneManifestItem(BaseModel):
    scene_id: str
    beat_index: int
    role: Literal["hook", "setup", "escalation", "twist", "payoff"]
    duration: float = Field(..., ge=0.5, le=15.0)
    start_s: float = 0.0
    end_s: float = 0.0
    environment_id: str
    characters: list[str]
    actions: list[CharacterBeatPlacement]
    camera: CameraMove
    lighting: LightingSpec
    narration: str
    visual_description: str
    sound_effects: str
    sfx_cue: Literal["none", "whoosh", "pop", "ding", "riser", "impact", "chime"] = "whoosh"
    transition: Literal["cut", "crossfade", "whip", "flash", "iris"] = "crossfade"


class CinematicProject(BaseModel):
    project_id: str
    idea: str
    title: str
    reference_channel: str
    channel_slug: str
    archetype: str
    target_duration_s: float = Field(..., ge=8.0, le=60.0)
    word_count: int
    creation_date: str
    project_dir: str
    voice: str = "am_michael"
    speed: float = 1.10
    music_mood: Literal["ambient_cosmos", "kinetic_pulse", "tension_drop"] = "tension_drop"
    background_music_instructions: str
    research_sources: list[dict[str, Any]] = Field(default_factory=list)
    characters: list[CharacterSpec]
    environments: list[EnvironmentSpec]
    scenes: list[SceneManifestItem]
    metadata: dict[str, Any] = Field(default_factory=dict)
    approved_for_final: bool = False
    production_status: str = "planned"
    qc_report: dict[str, Any] = Field(default_factory=dict)
