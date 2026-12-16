"""Automated Quality Control (QC) for Mode B Cinematic 3D videos."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

from studio.audio import measure_audio_levels
from studio.cinematic.renderer import load_cinematic_project, save_cinematic_project
from studio.config import CONFIG
from studio.video import probe_video


def _extract_frame(mp4_path: Path, t_sec: float, out_jpg: Path) -> bool:
    res = subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{max(0.0, t_sec):.3f}",
            "-i",
            str(mp4_path),
            "-vframes",
            "1",
            "-q:v",
            "3",
            str(out_jpg),
        ],
        capture_output=True,
    )
    return res.returncode == 0 and out_jpg.exists()


def _frame_stats(jpg_path: Path) -> tuple[float, float]:
    with Image.open(jpg_path) as im:
        gray = im.convert("L")
        st = ImageStat.Stat(gray)
        return float(st.mean[0]), float(st.stddev[0])


def _pair_motion_delta(jpg_a: Path, jpg_b: Path) -> float:
    with Image.open(jpg_a) as ia, Image.open(jpg_b) as ib:
        diff = ImageChops.difference(ia.convert("RGB"), ib.convert("RGB"))
        st = ImageStat.Stat(diff)
        return float(sum(st.mean) / 3.0)


def _build_contact_sheet(frame_items: list[tuple[str, Path]], out_sheet: Path) -> Path | None:
    if not frame_items:
        return None
    thumbs: list[tuple[str, Image.Image]] = []
    cell_w, cell_h = 270, 480
    for label, path in frame_items[:6]:
        if path.exists():
            with Image.open(path) as im:
                thumbs.append((label, im.convert("RGB").resize((cell_w, cell_h))))
    if not thumbs:
        return None

    cols = min(3, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (8, 12, 20))
    draw = ImageDraw.Draw(sheet)

    for idx, (label, img) in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x, y = c * cell_w, r * cell_h
        sheet.paste(img, (x, y))
        draw.rectangle([x + 6, y + 6, x + cell_w - 6, y + 32], fill=(7, 11, 20))
        draw.text((x + 12, y + 13), label[:32], fill=(255, 230, 0))

    sheet.save(out_sheet, quality=90)
    return out_sheet


def _parse_probe_summary(raw_probe: dict) -> dict:
    streams = raw_probe.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), {})
    fmt = raw_probe.get("format") or {}

    fps = 0.0
    rate = str(v_stream.get("r_frame_rate") or "")
    if "/" in rate:
        num, _, den = rate.partition("/")
        try:
            fps = float(num) / max(1.0, float(den))
        except Exception:
            fps = 0.0

    try:
        dur = float(fmt.get("duration") or v_stream.get("duration") or 0.0)
    except Exception:
        dur = 0.0

    return {
        "video_codec": v_stream.get("codec_name"),
        "audio_codec": a_stream.get("codec_name"),
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "fps": round(fps, 2),
        "duration_s": round(dur, 3),
        "size_bytes": int(fmt.get("size") or 0),
    }


def run_cinematic_qc(
    project_dir: Path | str,
    preview: bool = False,
    min_motion_delta: float = 0.25,
) -> dict:
    """Inspect rendered MP4 + project assets and write qc_report.json & qc_sheet.jpg."""
    pdir = Path(project_dir)
    issues: list[str] = []
    warnings: list[str] = []

    project = load_cinematic_project(pdir)
    mp4_path = pdir / ("preview_3d.mp4" if preview else "final_3d.mp4")

    # 1. Required asset presence check
    required_files = {
        "cinematic_project": pdir / "cinematic_project.json",
        "vo_wav": pdir / "vo.wav",
        "mixed_audio": pdir / "mixed_audio.wav",
        "captions": pdir / "captions_chunks.json",
        "video_mp4": mp4_path,
    }
    missing_assets = [k for k, p in required_files.items() if not p.exists()]
    if missing_assets:
        issues.append(f"Missing assets: {', '.join(missing_assets)}")

    # 2. Structural & Character/Environment consistency check
    char_ids = {c.character_id for c in project.characters}
    env_ids = {e.environment_id for e in project.environments}
    for c in project.characters:
        if c.archetype == "glb_custom" and c.glb_path and not Path(c.glb_path).exists():
            warnings.append(f"Character {c.character_id} GLB missing ({c.glb_path}); fallback stylized active.")
    for sc in project.scenes:
        if sc.environment_id not in env_ids:
            issues.append(f"Scene {sc.scene_id} references unknown environment {sc.environment_id}")
        for cid in sc.characters:
            if cid not in char_ids:
                issues.append(f"Scene {sc.scene_id} references unknown character {cid}")
        for act in sc.actions:
            if act.character_id not in char_ids:
                issues.append(f"Scene {sc.scene_id} action references unknown character {act.character_id}")
        if sc.end_s <= sc.start_s:
            issues.append(f"Scene {sc.scene_id} has invalid timeline {sc.start_s}..{sc.end_s}")

    probe: dict = {}
    audio_levels: dict = {}
    sampled_frames: list[dict] = []
    motion_deltas: list[float] = []
    qc_sheet_path: Path | None = None

    if mp4_path.exists():
        raw_probe = probe_video(mp4_path)
        probe = _parse_probe_summary(raw_probe)
        expected_w, expected_h = (540, 960) if preview else (CONFIG.width, CONFIG.height)
        expected_fps = 15.0 if preview else float(CONFIG.fps)

        if probe.get("video_codec") != "h264":
            issues.append(f"Expected h264 video codec, got {probe.get('video_codec')}")
        if probe.get("audio_codec") != "aac":
            issues.append(f"Expected aac audio codec, got {probe.get('audio_codec')}")
        if probe.get("width") != expected_w or probe.get("height") != expected_h:
            issues.append(
                f"Expected resolution {expected_w}x{expected_h}, got {probe.get('width')}x{probe.get('height')}"
            )
        if abs(float(probe.get("fps", 0)) - expected_fps) > 1.0:
            issues.append(f"Expected ~{expected_fps} FPS, got {probe.get('fps')}")

        # Aspect ratio 9:16
        w = float(probe.get("width") or 1)
        h = float(probe.get("height") or 1)
        if abs((w / h) - (9.0 / 16.0)) > 0.02:
            issues.append(f"Invalid aspect ratio {w}/{h} (expected 9:16)")

        # Audio / Video sync check
        v_dur = float(probe.get("duration_s", 0.0))
        expected_dur = float(project.scenes[-1].end_s if project.scenes else project.target_duration_s)
        if abs(v_dur - expected_dur) > 0.75:
            issues.append(f"Scene timeline ({expected_dur:.2f}s) mismatches MP4 duration ({v_dur:.2f}s)")

        if required_files["mixed_audio"].exists():
            a_probe = subprocess.run(
                [
                    CONFIG.ffprobe_bin,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "json",
                    str(required_files["mixed_audio"]),
                ],
                capture_output=True,
                text=True,
            )
            try:
                a_dur = float(json.loads(a_probe.stdout)["format"]["duration"])
                if abs(v_dur - a_dur) > 0.65:
                    issues.append(f"Audio/video duration drift: video={v_dur:.2f}s vs audio={a_dur:.2f}s")
            except Exception:
                warnings.append("Could not parse mixed_audio duration for sync delta.")

        # Audio levels (no silence, no harsh clipping)
        audio_levels = measure_audio_levels(mp4_path)
        if audio_levels.get("mean_volume_db", -99.0) < -42.0:
            issues.append(f"Audio too quiet/silent: mean={audio_levels.get('mean_volume_db')} dB")
        if audio_levels.get("max_volume_db", -1.0) > 0.1:
            issues.append(f"Audio clipping detected: max={audio_levels.get('max_volume_db')} dB")

        # Visual frame inspection: black frames + broken/frozen animation
        qc_dir = pdir / ("qc_preview_frames" if preview else "qc_final_frames")
        qc_dir.mkdir(parents=True, exist_ok=True)
        contact_inputs: list[tuple[str, Path]] = []

        sample_points = []
        for sc in project.scenes:
            mid = (float(sc.start_s) + float(sc.end_s)) * 0.5
            mid = min(max(0.25, mid), max(0.35, v_dur - 0.55))
            sample_points.append((sc.scene_id, mid))

        # Deduplicate evenly up to 6 scene checks
        for idx, (label, ts) in enumerate(sample_points[:6]):
            f_a = qc_dir / f"qc_{idx}_a.jpg"
            f_b = qc_dir / f"qc_{idx}_b.jpg"
            ok_a = _extract_frame(mp4_path, ts, f_a)
            ok_b = _extract_frame(mp4_path, min(v_dur - 0.08, ts + 0.45), f_b)
            if not ok_a:
                issues.append(f"Failed to decode frame at t={ts:.2f}s ({label})")
                continue
            mean_luma, std_luma = _frame_stats(f_a)
            is_black = mean_luma < 8.0 and std_luma < 4.0
            if is_black:
                issues.append(f"Black/blank frame detected at {label} (t={ts:.2f}s, mean={mean_luma:.1f})")

            delta = _pair_motion_delta(f_a, f_b) if ok_b else 0.0
            motion_deltas.append(round(delta, 3))
            sampled_frames.append(
                {
                    "label": label,
                    "t_sec": round(ts, 2),
                    "mean_luma": round(mean_luma, 2),
                    "std_luma": round(std_luma, 2),
                    "motion_delta_045s": round(delta, 3),
                }
            )
            contact_inputs.append((f"{label} ({ts:.1f}s)", f_a))

        if motion_deltas and max(motion_deltas) < min_motion_delta:
            issues.append(
                f"Frozen/broken animation detected: max frame delta across video is {max(motion_deltas):.3f} < {min_motion_delta}"
            )
        elif motion_deltas and sum(delta < min_motion_delta for delta in motion_deltas) == len(motion_deltas):
            issues.append("Every sampled scene shows near-zero motion")

        qc_sheet_path = _build_contact_sheet(
            contact_inputs,
            pdir / ("qc_sheet_preview.jpg" if preview else "qc_sheet.jpg"),
        )

    passed = len(issues) == 0
    report = {
        "passed": passed,
        "preview": preview,
        "video_path": str(mp4_path),
        "qc_sheet_path": str(qc_sheet_path) if qc_sheet_path else "",
        "issues": issues,
        "warnings": warnings,
        "probe": probe,
        "audio_levels": audio_levels,
        "sampled_frames": sampled_frames,
        "max_motion_delta": max(motion_deltas) if motion_deltas else 0.0,
    }

    report_name = "qc_report_preview.json" if preview else "qc_report.json"
    (pdir / report_name).write_text(json.dumps(report, indent=2), encoding="utf-8")

    project.qc_report = report
    if not preview:
        project.production_status = "qc_passed" if passed else "qc_failed"
    else:
        project.production_status = "preview_qc_passed" if passed else "preview_qc_failed"
    save_cinematic_project(project)
    return report
