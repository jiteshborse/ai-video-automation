"""Manual-only Instagram Reels package exporter (MP4 + ready-to-copy caption)."""

from __future__ import annotations

import json
from pathlib import Path

from studio.models import MetadataBundle
from studio.video import probe_video


def _validate_reel_video(mp4_path: Path) -> dict:
    if not mp4_path.exists():
        raise FileNotFoundError(f"Video file not found: {mp4_path}")
    info = probe_video(mp4_path)
    video_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    if not video_streams:
        raise ValueError("No video stream found in MP4.")
    vs = video_streams[0]
    w, h = int(vs["width"]), int(vs["height"])
    dur = float(info["format"]["duration"])
    if h <= w:
        raise ValueError(f"Instagram Reels requires vertical video (got {w}x{h}).")
    if dur > 90.0:
        raise ValueError(f"Instagram Reels duration must be <= 90s (got {dur:.2f}s).")
    return {"width": w, "height": h, "duration_s": dur}


def export_instagram_manual_bundle(
    mp4_path: Path,
    metadata: MetadataBundle,
    out_dir: Path,
) -> dict:
    """Save ready-to-copy instagram_caption.txt and bundle JSON for manual posting."""
    specs = _validate_reel_video(mp4_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    caption_text = metadata.instagram_caption[:2200].strip()
    caption_txt_path = out_dir / "instagram_caption.txt"
    caption_txt_path.write_text(caption_text + "\n", encoding="utf-8")

    bundle = {
        "platform": "instagram_reels",
        "posting_mode": "manual_only",
        "status": "manual_ready",
        "video_file": str(mp4_path),
        "caption_file": str(caption_txt_path),
        "video_specs": specs,
        "caption": caption_text,
        "hashtags": metadata.hashtags,
    }
    bundle_path = out_dir / "instagram_manual_bundle.json"
    bundle_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")

    # Keep backwards-compatible instagram_publish_plan.json name pointing to manual bundle
    plan_path = out_dir / "instagram_publish_plan.json"
    plan_path.write_text(json.dumps({**bundle, "mode": "manual_only"}, indent=2), encoding="utf-8")

    return {
        "status": "manual_ready",
        "posting_mode": "manual_only",
        "mp4_path": str(mp4_path),
        "caption_path": str(caption_txt_path),
        "bundle_path": str(bundle_path),
        "plan_path": str(plan_path),
    }


def publish_instagram_reel(
    mp4_path: Path,
    metadata: MetadataBundle,
    out_dir: Path,
    public_video_url: str | None = None,
    confirm_publish: bool = False,
) -> dict:
    """Backwards-compatible wrapper that strictly prepares manual posting assets only."""
    _ = (public_video_url, confirm_publish)
    res = export_instagram_manual_bundle(mp4_path=mp4_path, metadata=metadata, out_dir=out_dir)
    return {
        "status": "manual_ready",
        "message": "Instagram is configured for manual posting only. Use final_short.mp4 and instagram_caption.txt.",
        **res,
    }
