"""Centralized paths, hardware constraints, and runtime settings."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env", override=False)
STORAGE_ROOT = Path(os.getenv("STUDIO_STORAGE_ROOT", str(ROOT_DIR)))

CATEGORIES: tuple[str, ...] = (
    "Strange History",
    "Science Explained",
    "Mysteries",
    "Business Stories",
    "Survival Scenarios",
)


@dataclass(frozen=True)
class StudioConfig:
    root_dir: Path = ROOT_DIR
    bin_dir: Path = ROOT_DIR / "bin"
    assets_dir: Path = ROOT_DIR / "assets"
    music_dir: Path = ROOT_DIR / "assets" / "music"
    sfx_dir: Path = ROOT_DIR / "assets" / "sfx"
    data_dir: Path = STORAGE_ROOT / "data"
    history_db: Path = STORAGE_ROOT / "data" / "content_history.db"
    models_dir: Path = STORAGE_ROOT / "models"
    kokoro_dir: Path = STORAGE_ROOT / "models" / "kokoro"
    whisper_dir: Path = STORAGE_ROOT / "models" / "whisper"
    web_scenes_dir: Path = ROOT_DIR / "web_scenes"
    web_cinematic_dir: Path = ROOT_DIR / "web_cinematic"
    reference_clips_dir: Path = Path(os.getenv("REFERENCE_CLIPS_DIR", r"D:\reference clips"))
    reference_analysis_dir: Path = ROOT_DIR / "reference_analysis"
    output_dir: Path = STORAGE_ROOT / "output"
    credentials_dir: Path = STORAGE_ROOT / "credentials"
    logs_dir: Path = STORAGE_ROOT / "logs"

    # Optional Vision & Blender overrides (all optional; heuristic + Three.js WebGL2 are default)
    vision_provider: str = os.getenv("VISION_PROVIDER", "heuristic")
    ollama_vision_model: str = os.getenv("OLLAMA_VISION_MODEL", "")
    optional_blender_exe: str = os.getenv("OPTIONAL_BLENDER_EXE", "")

    # Daily Automation Schedule (Asia/Kolkata)
    timezone_name: str = "Asia/Kolkata"
    daily_produce_hhmm: str = "09:00"
    daily_publish_hhmm: str = "14:30"

    # Video output spec (9:16 vertical Shorts/Reels)
    width: int = 1080
    height: int = 1920
    fps: int = 30
    min_duration_s: float = 25.0
    max_duration_s: float = 30.0
    target_min_words: int = 58
    target_max_words: int = 74

    # Local AI speech & alignment defaults (tuned for 8 GB RAM CPU)
    default_voice: str = "am_michael"
    default_speed: float = 1.12
    whisper_model: str = "base.en"
    whisper_compute_type: str = "int8"

    # Optional Ollama (disabled by default to preserve 8 GB RAM)
    enable_ollama: bool = os.getenv("ENABLE_OLLAMA", "false").lower() == "true"
    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")

    @property
    def ffmpeg_bin(self) -> str:
        local = self.bin_dir / "ffmpeg.exe"
        if local.exists():
            return str(local)
        found = shutil.which("ffmpeg")
        if found:
            return found
        raise FileNotFoundError(f"ffmpeg.exe not found in {self.bin_dir} or on PATH.")

    @property
    def ffprobe_bin(self) -> str:
        local = self.bin_dir / "ffprobe.exe"
        if local.exists():
            return str(local)
        found = shutil.which("ffprobe")
        if found:
            return found
        raise FileNotFoundError(f"ffprobe.exe not found in {self.bin_dir} or on PATH.")

    @staticmethod
    def browser_executable() -> tuple[str | None, str | None]:
        """Return (channel, executable_path) for an installed Chromium-based browser."""
        candidates = [
            ("chrome", Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")),
            ("msedge", Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")),
            ("msedge", Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")),
        ]
        for channel, path in candidates:
            if path.exists():
                return channel, str(path)
        for bin_name in ("google-chrome", "chromium", "chromium-browser"):
            found = shutil.which(bin_name)
            if found:
                return None, found
        return None, None

    def ensure_dirs(self) -> None:
        for d in (
            self.bin_dir,
            self.music_dir,
            self.sfx_dir,
            self.data_dir,
            self.kokoro_dir,
            self.whisper_dir,
            self.output_dir,
            self.logs_dir,
            self.credentials_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


CONFIG = StudioConfig()
