"""Deterministic Playwright 2.5D/3D-style renderer, preview mode, and MP4 validator."""

from __future__ import annotations

import base64
import io
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageStat

from studio.audio import measure_audio_levels
from studio.config import CONFIG
from studio.models import ProductionPackage, validate_production_json


def _pick_video_encoder(fast: bool = False) -> list[str]:
    """Use NVIDIA h264_nvenc if GTX 1650 Ti encoder succeeds, else libx264."""
    try:
        probe = subprocess.run(
            [
                CONFIG.ffmpeg_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x256:d=0.1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            timeout=10,
        )
        if probe.returncode == 0:
            preset = "p1" if fast else "p4"
            return ["-c:v", "h264_nvenc", "-preset", preset, "-cq", "22" if fast else "19", "-pix_fmt", "yuv420p"]
    except Exception:
        pass
    preset = "ultrafast" if fast else "medium"
    crf = "23" if fast else "18"
    return ["-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p"]


def probe_video(mp4_path: Path) -> dict:
    """Inspect rendered MP4 streams via ffprobe."""
    res = subprocess.run(
        [
            CONFIG.ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,r_frame_rate,duration",
            "-show_entries",
            "format=duration,size",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def validate_rendered_video(mp4_path: Path, preview: bool = False) -> dict:
    """Automatically validate duration, resolution, FPS, H.264, and AAC before completion."""
    if not mp4_path.exists() or mp4_path.stat().st_size < 50_000:
        raise RuntimeError(f"Rendered MP4 missing or too small: {mp4_path}")

    info = probe_video(mp4_path)
    v_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    a_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if not v_streams:
        raise RuntimeError("MP4 validation failed: missing video stream")
    if not a_streams:
        raise RuntimeError("MP4 validation failed: missing audio stream")

    vs = v_streams[0]
    aus = a_streams[0]
    exp_w, exp_h = (540, 960) if preview else (CONFIG.width, CONFIG.height)
    exp_fps = 15 if preview else CONFIG.fps

    if vs.get("codec_name") != "h264":
        raise RuntimeError(f"MP4 validation failed: expected h264 video, got {vs.get('codec_name')}")
    if aus.get("codec_name") != "aac":
        raise RuntimeError(f"MP4 validation failed: expected aac audio, got {aus.get('codec_name')}")
    if int(vs.get("width", 0)) != exp_w or int(vs.get("height", 0)) != exp_h:
        raise RuntimeError(
            f"MP4 validation failed: expected {exp_w}x{exp_h}, got {vs.get('width')}x{vs.get('height')}"
        )

    num, _, den = str(vs.get("r_frame_rate", "0/1")).partition("/")
    fps_val = float(num) / max(1.0, float(den or 1.0))
    if abs(fps_val - exp_fps) > 0.5:
        raise RuntimeError(f"MP4 validation failed: expected {exp_fps} FPS, got {fps_val:.2f}")

    dur = float(info.get("format", {}).get("duration", 0.0))
    if not (CONFIG.min_duration_s <= dur <= CONFIG.max_duration_s):
        raise RuntimeError(
            f"MP4 validation failed: duration {dur:.2f}s outside {CONFIG.min_duration_s}-{CONFIG.max_duration_s}s"
        )

    return {
        "valid": True,
        "preview": preview,
        "video_codec": vs["codec_name"],
        "audio_codec": aus["codec_name"],
        "width": int(vs["width"]),
        "height": int(vs["height"]),
        "fps": round(fps_val, 2),
        "duration_s": round(dur, 3),
        "size_bytes": int(info["format"]["size"]),
    }


def _check_frame_nonblank(mp4_path: Path, timestamp_s: float) -> float:
    """Extract one PNG frame at timestamp_s via FFmpeg and return mean RGB stddev."""
    proc = subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{timestamp_s:.2f}",
            "-i",
            str(mp4_path),
            "-frames:v",
            "1",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    img = Image.open(io.BytesIO(proc.stdout)).convert("RGB")
    stat = ImageStat.Stat(img)
    return sum(stat.stddev) / 3.0


def verify_production_completeness(prod_dir: Path, preview: bool = False) -> dict:
    """Verify valid visuals, non-silent audio, subtitles, and 25-30s 1080x1920 MP4 before publish."""
    pkg_path = prod_dir / "concept_package.json"
    if not pkg_path.exists():
        raise RuntimeError(f"Incomplete production: missing {pkg_path}")
    pkg = validate_production_json(pkg_path)

    mp4_path = prod_dir / ("preview_short.mp4" if preview else "final_short.mp4")
    video_info = validate_rendered_video(mp4_path, preview=preview)

    # 1. Verify visuals are non-blank
    std_early = _check_frame_nonblank(mp4_path, 2.0)
    std_mid = _check_frame_nonblank(mp4_path, min(video_info["duration_s"] - 1.0, 14.0))
    if std_early < 5.0 or std_mid < 5.0:
        raise RuntimeError(
            f"Visual verification failed: blank or flat frames (stddev {std_early:.2f}, {std_mid:.2f})"
        )

    # 2. Verify audio stream has audible signal and no severe clipping
    if not (prod_dir / "vo.wav").exists():
        raise RuntimeError("Incomplete production: missing separate vo.wav narration")
    audio_levels = measure_audio_levels(mp4_path)
    if audio_levels["mean_volume_db"] < -55.0:
        raise RuntimeError(f"Audio verification failed: track is silent ({audio_levels})")
    if audio_levels["max_volume_db"] > -0.2:
        raise RuntimeError(f"Audio verification failed: clipping detected ({audio_levels})")

    # 3. Verify subtitles exist and contain aligned chunks + ASS dialogue lines
    chunks_path = prod_dir / "captions_chunks.json"
    ass_path = prod_dir / "captions.ass"
    if not chunks_path.exists() or not ass_path.exists():
        raise RuntimeError("Incomplete production: missing subtitle files (captions_chunks.json / captions.ass)")
    chunks_raw = json.loads(chunks_path.read_text(encoding="utf-8"))
    chunks = chunks_raw if isinstance(chunks_raw, list) else chunks_raw.get("chunks", [])
    if len(chunks) < 8:
        raise RuntimeError(f"Subtitle verification failed: too few caption chunks ({len(chunks)})")
    ass_text = ass_path.read_text(encoding="utf-8")
    if "Dialogue:" not in ass_text:
        raise RuntimeError("Subtitle verification failed: no Dialogue events in captions.ass")

    return {
        "complete": True,
        "concept_id": pkg.concept_id,
        "mp4_path": str(mp4_path),
        "video": video_info,
        "visual_stddev": [round(std_early, 2), round(std_mid, 2)],
        "audio_levels": audio_levels,
        "subtitle_chunks": len(chunks),
    }


def render_video(
    concept: ProductionPackage,
    timing_payload: dict,
    captions_chunks_path: Path,
    mixed_audio_path: Path,
    out_mp4_path: Path,
    make_sheet: bool = True,
    preview: bool = False,
    style_override: str | None = None,
) -> dict:
    """Validate ProductionPackage, render 5-7 animated scenes, mux audio, and validate MP4."""
    from playwright.sync_api import sync_playwright

    validated = validate_production_json(concept.model_dump())
    duration_s = float(timing_payload["duration_s"])
    fps = 15 if preview else CONFIG.fps
    out_w, out_h = (540, 960) if preview else (CONFIG.width, CONFIG.height)
    total_frames = max(1, int(round(duration_s * fps)))
    captions = json.loads(captions_chunks_path.read_text(encoding="utf-8"))

    concept_dict = validated.model_dump()
    concept_dict["pillar"] = validated.category
    concept_dict["scenes"] = concept_dict["storyboard"]
    if style_override:
        concept_dict["visual_style"] = style_override

    show_payload = {
        "concept": concept_dict,
        "duration_s": duration_s,
        "captions": captions,
    }

    _, browser_exe = CONFIG.browser_executable()
    engine_url = (CONFIG.web_scenes_dir / "engine.html").resolve().as_uri()
    out_mp4_path.parent.mkdir(parents=True, exist_ok=True)
    encoder_args = _pick_video_encoder(fast=preview)

    vf_scale = f"scale={out_w}:{out_h}:flags=fast_bilinear," if preview else ""
    ffmpeg_cmd = [
        CONFIG.ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-framerate",
        str(fps),
        "-i",
        "-",
        "-i",
        str(mixed_audio_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        *([ "-vf", vf_scale.rstrip(",") ] if vf_scale else []),
        *encoder_args,
        "-c:a",
        "aac",
        "-b:a",
        "128k" if preview else "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_mp4_path),
    ]

    thumb_path = out_mp4_path.with_name("preview_thumbnail.jpg" if preview else "thumbnail.jpg")
    thumb_frame_idx = min(total_frames - 1, int(1.6 * fps))
    jpeg_q = 0.78 if preview else 0.92

    with sync_playwright() as p:
        launch_kwargs: dict = {"headless": True}
        if browser_exe:
            launch_kwargs["executable_path"] = browser_exe
        browser = p.chromium.launch(**launch_kwargs)
        # Render in 1080x1920 logical coordinate space (or scaled viewport for preview)
        page = browser.new_page(viewport={"width": CONFIG.width, "height": CONFIG.height})
        page.goto(engine_url, wait_until="load")
        ok = page.evaluate("(payload) => window.initShow(payload)", show_payload)
        if not ok:
            browser.close()
            raise RuntimeError("Failed to initialize web_scenes/engine.html")

        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for frame_idx in range(total_frames):
                t = frame_idx / fps
                b64_data_url = page.evaluate(
                    "([t, q]) => { window.renderAtTime(t); return document.getElementById('stage').toDataURL('image/jpeg', q); }",
                    [t, jpeg_q],
                )
                jpeg_bytes = base64.b64decode(b64_data_url.split(",", 1)[1])
                proc.stdin.write(jpeg_bytes)
                if frame_idx == thumb_frame_idx:
                    thumb_path.write_bytes(jpeg_bytes)
            proc.stdin.close()
            stderr_bytes = proc.stderr.read() if proc.stderr else b""
            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"FFmpeg video encode failed ({ret}): {stderr_bytes.decode(errors='ignore')}")
        finally:
            if proc.poll() is None:
                proc.kill()
            browser.close()

    validation = validate_rendered_video(out_mp4_path, preview=preview)

    sheet_path = out_mp4_path.with_name(f"{out_mp4_path.stem}_sheet.jpg")
    if make_sheet:
        subprocess.run(
            [
                CONFIG.ffmpeg_bin,
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(out_mp4_path),
                "-vf",
                "fps=0.5,scale=216:-1,tile=5x3",
                "-frames:v",
                "1",
                str(sheet_path),
            ],
            check=True,
        )

    return {
        "mp4_path": str(out_mp4_path),
        "thumbnail_path": str(thumb_path),
        "sheet_path": str(sheet_path) if make_sheet and sheet_path.exists() else None,
        "encoder": encoder_args[1],
        "visual_style": concept_dict["visual_style"],
        "preview": preview,
        "frames_rendered": total_frames,
        "validation": validation,
        "probe": probe_video(out_mp4_path),
    }
