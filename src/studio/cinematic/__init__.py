"""Mode B: Cinematic 3D Animation engine, reference analyzer, planner, renderer, and QC."""

from studio.cinematic.analyzer import (
    VisionAnalyzerProvider,
    analyze_reference_channels,
    list_style_bibles,
    load_style_bible,
    update_style_bible,
)
from studio.cinematic.models import CinematicProject, SceneManifestItem
from studio.cinematic.planner import plan_cinematic_project, save_cinematic_stage_files
from studio.cinematic.qc import run_cinematic_qc
from studio.cinematic.renderer import (
    approve_cinematic_project,
    load_cinematic_project,
    render_cinematic_project,
    save_cinematic_project,
)

__all__ = [
    "CinematicProject",
    "SceneManifestItem",
    "VisionAnalyzerProvider",
    "analyze_reference_channels",
    "approve_cinematic_project",
    "list_style_bibles",
    "load_cinematic_project",
    "load_style_bible",
    "plan_cinematic_project",
    "render_cinematic_project",
    "run_cinematic_qc",
    "save_cinematic_project",
    "save_cinematic_stage_files",
    "update_style_bible",
]
