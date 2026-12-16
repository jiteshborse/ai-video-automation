"""Reference video discovery, FFprobe metadata, FFmpeg frame extraction, and Style Bible builder."""

from __future__ import annotations

import json
import re
import subprocess
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageStat

from studio.config import CONFIG

SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}

# Channel archetype hints for non-AI fallback & initial creative direction
CHANNEL_ARCHETYPES: dict[str, dict[str, Any]] = {
    "zelva": {
        "archetype": "cinematic_2d_3d_hybrid",
        "character_style": "cinematic_stylized",
        "camera_style": "Dynamic establishing push-ins, atmospheric over-the-shoulder, dramatic low-angle reveals",
        "lighting_style": "Volumetric rim light, warm key vs cool shadow contrast, atmospheric haze",
        "pacing": "Story-driven 2.5-4.0s cinematic beats with environmental storytelling",
    },
    "ricks-clips": {
        "archetype": "3d_environment_2d_stickman",
        "character_style": "stickman_3d",
        "camera_style": "Fast 1.5-2.5s whip pans, tracking dollies, comedic reaction close-ups",
        "lighting_style": "Rich PBR 3D studio/world lighting contrasted with crisp high-contrast stickman",
        "pacing": "Snappy 1.5-2.5s story beats with expressive pose shifts",
    },
    "zack-d-films": {
        "archetype": "3d_medical_physics_explainer",
        "character_style": "cinematic_stylized",
        "camera_style": "Macro cutaway push-ins, orbital inspections, rapid 1.2-2.2s cause-and-effect cuts",
        "lighting_style": "Clean 3-point clinical PBR lighting, subsurface highlights, X-ray rim glow",
        "pacing": "Hook-first rapid escalation (1.2-2.2s shots) with deadpan narration",
    },
    "engineered-within": {
        "archetype": "voxel_mechanical_explainer",
        "character_style": "voxel_pixel",
        "camera_style": "Isometric 3/4 orbits, mechanical cross-section zooms, steady pan sweeps",
        "lighting_style": "Crisp specular studio key, warm industrial accents, clean soft shadows",
        "pacing": "Methodical 2.0-3.0s step-by-step mechanical reveal",
    },
    "pixelate-past": {
        "archetype": "voxel_historical_story",
        "character_style": "voxel_pixel",
        "camera_style": "Diorama pan & tilt, dramatic push-ins on pixel characters",
        "lighting_style": "Golden-hour / dramatic diorama rim light with soft ambient occlusion",
        "pacing": "Upbeat 1.8-2.8s rhythmic story cuts",
    },
}


def slugify_channel(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "channel"


def discover_reference_channels(root_dir: Path | None = None) -> dict[str, list[Path]]:
    """Discover channel subdirectories and supported video files under reference_clips/."""
    base = root_dir or CONFIG.reference_clips_dir
    if not base.exists():
        return {}
    channels: dict[str, list[Path]] = {}
    for entry in sorted(base.iterdir()):
        if entry.is_dir():
            vids = sorted(
                p for p in entry.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_VIDEO_EXTS
            )
            if vids:
                channels[entry.name] = vids
    # Also handle loose videos directly in root_dir under "Other-Channels"
    loose = sorted(p for p in base.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_VIDEO_EXTS)
    if loose:
        channels.setdefault("Other-Channels", []).extend(loose)
    return channels


def probe_reference_video(video_path: Path) -> dict[str, Any]:
    """Extract resolution, FPS, duration, and codec metadata via FFprobe."""
    res = subprocess.run(
        [
            CONFIG.ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,r_frame_rate,bit_rate",
            "-show_entries",
            "format=duration,size,bit_rate",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    raw = json.loads(res.stdout)
    vs = next((s for s in raw.get("streams", []) if s.get("codec_type") == "video"), {})
    aus = next((s for s in raw.get("streams", []) if s.get("codec_type") == "audio"), {})
    num, _, den = str(vs.get("r_frame_rate", "30/1")).partition("/")
    fps = round(float(num) / max(1.0, float(den or 1.0)), 2)
    dur = float(raw.get("format", {}).get("duration", 0.0))
    return {
        "file_name": video_path.name,
        "file_path": str(video_path),
        "size_bytes": int(raw.get("format", {}).get("size", 0)),
        "duration_s": round(dur, 3),
        "width": int(vs.get("width", 0)),
        "height": int(vs.get("height", 0)),
        "fps": fps,
        "video_codec": vs.get("codec_name", ""),
        "audio_codec": aus.get("codec_name", ""),
    }


def extract_representative_frames(
    video_path: Path,
    out_dir: Path,
    duration_s: float,
    num_frames: int = 6,
) -> list[Path]:
    """Extract evenly spaced representative JPEG frames using FFmpeg."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9\-_]+", "_", video_path.stem)[:40]
    extracted: list[Path] = []
    usable_dur = max(1.0, duration_s - 0.5)
    for i in range(num_frames):
        ts = round(0.25 + (usable_dur * i / max(1, num_frames - 1)), 2)
        dest = out_dir / f"{stem}_f{i + 1:02d}.jpg"
        if not dest.exists():
            subprocess.run(
                [
                    CONFIG.ffmpeg_bin,
                    "-y",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    str(video_path),
                    "-frames:v",
                    "1",
                    "-q:v",
                    "3",
                    str(dest),
                ],
                check=True,
            )
        if dest.exists():
            extracted.append(dest)
    return extracted


class VisionAnalyzerProvider(ABC):
    """Provider-independent interface for analyzing extracted reference frames."""

    @abstractmethod
    def analyze_frames(
        self,
        channel_name: str,
        frames: list[Path],
        metadata_list: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Return structured visual analysis for a set of reference frames."""


class HeuristicVisionAnalyzer(VisionAnalyzerProvider):
    """Zero-API local frame color, lighting, contrast, and motion-energy analyzer."""

    def analyze_frames(
        self,
        channel_name: str,
        frames: list[Path],
        metadata_list: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not frames:
            return {
                "provider": "heuristic",
                "palette_hex": ["#0B1020", "#1E293B", "#38BDF8", "#F59E0B", "#F8FAFC"],
                "avg_brightness": 0.35,
                "avg_saturation": 0.45,
                "avg_contrast": 0.40,
                "interframe_motion_score": 0.5,
                "lighting_mood": "dramatic_high_contrast",
            }

        brightness_vals: list[float] = []
        contrast_vals: list[float] = []
        sat_vals: list[float] = []
        color_buckets: dict[tuple[int, int, int], int] = {}
        motion_deltas: list[float] = []
        prev_arr: np.ndarray | None = None

        for fp in frames:
            with Image.open(fp) as im:
                rgb = im.convert("RGB").resize((160, 280))
                stat = ImageStat.Stat(rgb)
                mean_r, mean_g, mean_b = stat.mean
                brightness_vals.append((0.299 * mean_r + 0.587 * mean_g + 0.114 * mean_b) / 255.0)
                contrast_vals.append(sum(stat.stddev) / (3.0 * 128.0))

                hsv = rgb.convert("HSV")
                hsv_stat = ImageStat.Stat(hsv)
                sat_vals.append(hsv_stat.mean[1] / 255.0)

                # Quantize pixels into 24-level RGB buckets for dominant palette extraction
                arr = np.asarray(rgb, dtype=np.uint8)
                if prev_arr is not None and prev_arr.shape == arr.shape:
                    delta = float(np.mean(np.abs(arr.astype(np.float32) - prev_arr.astype(np.float32)))) / 255.0
                    motion_deltas.append(delta)
                prev_arr = arr

                q = (arr // 32) * 32 + 16
                flat = q.reshape(-1, 3)
                # Sample every 4th pixel for speed on 8 GB RAM
                for r, g, b in flat[::4]:
                    key = (int(r), int(g), int(b))
                    color_buckets[key] = color_buckets.get(key, 0) + 1

        top_colors = sorted(color_buckets.items(), key=lambda kv: kv[1], reverse=True)[:5]
        palette_hex = [f"#{r:02X}{g:02X}{b:02X}" for (r, g, b), _ in top_colors]
        while len(palette_hex) < 5:
            palette_hex.append("#38BDF8")

        avg_b = round(float(np.mean(brightness_vals)), 3)
        avg_s = round(float(np.mean(sat_vals)), 3)
        avg_c = round(float(np.mean(contrast_vals)), 3)
        avg_motion = round(float(np.mean(motion_deltas)) if motion_deltas else 0.25, 3)

        if avg_b < 0.30:
            mood = "dark_dramatic_rim_light"
        elif avg_b > 0.62:
            mood = "bright_clean_studio"
        elif avg_s > 0.50:
            mood = "vibrant_stylized_3d"
        else:
            mood = "balanced_cinematic_contrast"

        avg_dur = round(float(np.mean([m["duration_s"] for m in metadata_list])) if metadata_list else 30.0, 2)
        return {
            "provider": "heuristic_local",
            "frames_analyzed": len(frames),
            "avg_clip_duration_s": avg_dur,
            "palette_hex": palette_hex,
            "avg_brightness": avg_b,
            "avg_saturation": avg_s,
            "avg_contrast": avg_c,
            "interframe_motion_score": avg_motion,
            "lighting_mood": mood,
        }


class OllamaVisionAnalyzer(VisionAnalyzerProvider):
    """Optional local Ollama multimodal vision analyzer with automatic heuristic fallback."""

    def __init__(self, model: str, url: str) -> None:
        self.model = model
        self.url = url.rstrip("/")
        self._fallback = HeuristicVisionAnalyzer()

    def analyze_frames(
        self,
        channel_name: str,
        frames: list[Path],
        metadata_list: list[dict[str, Any]],
    ) -> dict[str, Any]:
        base = self._fallback.analyze_frames(channel_name, frames, metadata_list)
        if not self.model or not frames:
            return base
        import base64

        sample_b64 = [base64.b64encode(p.read_bytes()).decode("ascii") for p in frames[:3]]
        try:
            resp = requests.post(
                f"{self.url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": (
                        f"Analyze these frames from channel '{channel_name}'. "
                        "Describe visual style, character type, lighting, and camera motion concisely in JSON "
                        "with keys: visual_notes, lighting_mood, camera_notes."
                    ),
                    "images": sample_b64,
                    "stream": False,
                    "format": "json",
                },
                timeout=30,
            )
            resp.raise_for_status()
            extra = json.loads(resp.json().get("response", "{}"))
            base["provider"] = f"ollama:{self.model}+heuristic"
            base["vision_notes"] = extra
        except Exception:
            base["provider"] = "heuristic_local (ollama_unavailable)"
        return base


def get_vision_analyzer() -> VisionAnalyzerProvider:
    if CONFIG.vision_provider == "ollama" and CONFIG.ollama_vision_model:
        return OllamaVisionAnalyzer(CONFIG.ollama_vision_model, CONFIG.ollama_url)
    return HeuristicVisionAnalyzer()


def _build_style_bible(
    channel_name: str,
    channel_slug: str,
    metadata_list: list[dict[str, Any]],
    visual_analysis: dict[str, Any],
    existing_overrides: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    preset = CHANNEL_ARCHETYPES.get(
        channel_slug,
        {
            "archetype": "cinematic_3d_general",
            "character_style": "cinematic_stylized",
            "camera_style": "Dynamic push-ins, orbital framing, and over-the-shoulder tension shots",
            "lighting_style": "3-point PBR studio + volumetric rim lighting",
            "pacing": "Fast 1.8-3.0s scene progression",
        },
    )
    palette = visual_analysis.get("palette_hex", ["#0B1020", "#1E293B", "#38BDF8", "#F59E0B", "#F8FAFC"])
    bible: dict[str, Any] = {
        "channel_name": channel_name,
        "channel_slug": channel_slug,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_clip_count": len(metadata_list),
        "archetype": preset["archetype"],
        "character_style": preset["character_style"],
        "camera_style": preset["camera_style"],
        "lighting_style": preset["lighting_style"],
        "lighting_mood": visual_analysis.get("lighting_mood", "balanced_cinematic_contrast"),
        "pacing": preset["pacing"],
        "target_aspect": "9:16",
        "palette": {
            "primary_bg": palette[0],
            "secondary_bg": palette[1],
            "key_accent": palette[2],
            "highlight": palette[3],
            "foreground": palette[4],
        },
        "metrics": {
            "avg_clip_duration_s": visual_analysis.get("avg_clip_duration_s", 30.0),
            "avg_brightness": visual_analysis.get("avg_brightness", 0.35),
            "avg_saturation": visual_analysis.get("avg_saturation", 0.45),
            "avg_contrast": visual_analysis.get("avg_contrast", 0.40),
            "interframe_motion_score": visual_analysis.get("interframe_motion_score", 0.25),
        },
        "recurring_patterns": [
            "Immediate 0-2s visual hook with strong focal subject",
            "Vertical 9:16 framing keeping subject clear of bottom/right Shorts UI",
            f"Character rig archetype: {preset['character_style']}",
            f"Lighting profile: {preset['lighting_style']}",
        ],
        "manual_overrides": existing_overrides or {},
    }
    if existing_overrides:
        bible.update({k: v for k, v in existing_overrides.items() if k != "manual_overrides"})

    md_lines = [
        f"# Style Bible — {bible['channel_name']}",
        "",
        f"- **Channel Slug:** `{channel_slug}`",
        f"- **Clips Analyzed:** `{len(metadata_list)}`",
        f"- **Visual Archetype:** `{bible['archetype']}`",
        f"- **Character Rig Style:** `{bible['character_style']}`",
        f"- **Lighting Mood:** `{bible['lighting_mood']}` ({bible['lighting_style']})",
        f"- **Camera Direction:** {bible['camera_style']}",
        f"- **Pacing:** {bible['pacing']}",
        "",
        "## Extracted Color Palette",
        f"- Primary BG: `{bible['palette']['primary_bg']}`",
        f"- Secondary BG: `{bible['palette']['secondary_bg']}`",
        f"- Key Accent: `{bible['palette']['key_accent']}`",
        f"- Highlight: `{bible['palette']['highlight']}`",
        f"- Foreground: `{bible['palette']['foreground']}`",
        "",
        "## Recurring Visual Patterns",
        *[f"- {p}" for p in bible["recurring_patterns"]],
        "",
        "## Reference Clips",
        *[
            f"- `{m['file_name']}` ({m['width']}x{m['height']}, {m['fps']} fps, {m['duration_s']}s)"
            for m in metadata_list
        ],
        "",
    ]
    return bible, "\n".join(md_lines)


def analyze_reference_channels(
    clips_root: Path | None = None,
    analysis_root: Path | None = None,
    frames_per_clip: int = 6,
    provider: VisionAnalyzerProvider | None = None,
) -> dict[str, dict[str, Any]]:
    """Scan all reference channels, extract frames & metadata, and build Style Bibles."""
    src_root = clips_root or CONFIG.reference_clips_dir
    out_root = analysis_root or CONFIG.reference_analysis_dir
    out_root.mkdir(parents=True, exist_ok=True)

    channels = discover_reference_channels(src_root)
    analyzer = provider or get_vision_analyzer()
    summary: dict[str, dict[str, Any]] = {}

    for ch_name, video_paths in channels.items():
        ch_slug = slugify_channel(ch_name)
        ch_dir = out_root / ch_slug
        frames_dir = ch_dir / "representative_frames"
        ch_dir.mkdir(parents=True, exist_ok=True)

        metadata_list: list[dict[str, Any]] = []
        all_frames: list[Path] = []
        for vp in video_paths:
            meta = probe_reference_video(vp)
            metadata_list.append(meta)
            extracted = extract_representative_frames(
                vp, frames_dir, duration_s=max(2.0, meta["duration_s"]), num_frames=frames_per_clip
            )
            all_frames.extend(extracted)

        visual_analysis = analyzer.analyze_frames(ch_name, all_frames, metadata_list)

        # Preserve any manual overrides if style_bible.json already exists
        bible_json_path = ch_dir / "style_bible.json"
        existing_overrides: dict[str, Any] = {}
        if bible_json_path.exists():
            try:
                old = json.loads(bible_json_path.read_text(encoding="utf-8"))
                existing_overrides = old.get("manual_overrides", {})
            except Exception:
                existing_overrides = {}

        bible_dict, bible_md = _build_style_bible(
            ch_name, ch_slug, metadata_list, visual_analysis, existing_overrides=existing_overrides
        )

        (ch_dir / "reference_metadata.json").write_text(json.dumps(metadata_list, indent=2), encoding="utf-8")
        (ch_dir / "visual_analysis.json").write_text(json.dumps(visual_analysis, indent=2), encoding="utf-8")
        bible_json_path.write_text(json.dumps(bible_dict, indent=2), encoding="utf-8")
        (ch_dir / "style_bible.md").write_text(bible_md, encoding="utf-8")

        summary[ch_slug] = {
            "channel_name": ch_name,
            "channel_slug": ch_slug,
            "clip_count": len(metadata_list),
            "frame_count": len(all_frames),
            "style_bible_json": str(bible_json_path),
            "style_bible_md": str(ch_dir / "style_bible.md"),
            "character_style": bible_dict["character_style"],
            "archetype": bible_dict["archetype"],
        }

    (out_root / "channels_index.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def update_style_bible(channel_slug: str, overrides: dict[str, Any], analysis_root: Path | None = None) -> dict[str, Any]:
    """Allow manual review and correction of an extracted channel Style Bible."""
    out_root = analysis_root or CONFIG.reference_analysis_dir
    ch_dir = out_root / channel_slug
    bible_path = ch_dir / "style_bible.json"
    if not bible_path.exists():
        raise FileNotFoundError(f"Style Bible not found for {channel_slug} at {bible_path}")
    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    merged_overrides = {**bible.get("manual_overrides", {}), **overrides}
    bible["manual_overrides"] = merged_overrides
    bible.update({k: v for k, v in overrides.items() if k != "manual_overrides"})
    bible_path.write_text(json.dumps(bible, indent=2), encoding="utf-8")
    return bible


def load_style_bible(channel_slug: str, analysis_root: Path | None = None) -> dict[str, Any]:
    out_root = analysis_root or CONFIG.reference_analysis_dir
    bible_path = out_root / slugify_channel(channel_slug) / "style_bible.json"
    if not bible_path.exists():
        raise FileNotFoundError(f"Style Bible not found: {bible_path}")
    return json.loads(bible_path.read_text(encoding="utf-8"))


def list_style_bibles(analysis_root: Path | None = None) -> list[dict[str, Any]]:
    out_root = analysis_root or CONFIG.reference_analysis_dir
    if not out_root.exists():
        return []
    bibles: list[dict[str, Any]] = []
    for p in sorted(out_root.glob("*/style_bible.json")):
        try:
            bibles.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return bibles
