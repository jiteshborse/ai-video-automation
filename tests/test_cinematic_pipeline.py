"""Tests for Mode B: Reference Analysis, Cinematic 3D Engine, QC, CLI, and Dashboard."""

from __future__ import annotations

import json
import subprocess
import threading
import urllib.request
from pathlib import Path

import pytest

from studio.cinematic import (
    VisionAnalyzerProvider,
    analyze_reference_channels,
    approve_cinematic_project,
    list_style_bibles,
    load_style_bible,
    plan_cinematic_project,
    render_cinematic_project,
    run_cinematic_qc,
    update_style_bible,
)
from studio.config import CONFIG
from studio.dashboard import create_dashboard_server
from studio.voiceover import ensure_kokoro_models


class _MockVisionProvider(VisionAnalyzerProvider):
    def analyze_frames(self, channel_name: str, frame_paths: list[Path], metadata: list[dict]) -> dict:
        return {
            "provider": "mock_vision_test",
            "frame_count": len(frame_paths),
            "palette": {
                "primary_bg": "#0A1020",
                "secondary_bg": "#1B2E4B",
                "key_accent": "#38BDF8",
                "highlight": "#FACC15",
                "foreground": "#F8FAFC",
            },
            "avg_brightness": 0.42,
            "avg_saturation": 0.61,
            "avg_contrast": 0.49,
            "interframe_motion_score": 0.33,
        }


def _make_sample_clip(out_mp4: Path, color: str = "blue", duration_s: float = 2.0) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=360x640:rate=15:duration={duration_s}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration_s}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(out_mp4),
        ],
        check=True,
    )


def test_dependencies_and_threejs_present():
    assert Path(CONFIG.ffmpeg_bin).exists()
    assert Path(CONFIG.ffprobe_bin).exists()
    assert (CONFIG.web_cinematic_dir / "node_modules" / "three" / "build" / "three.module.js").exists()
    assert (CONFIG.web_cinematic_dir / "index.html").exists()
    onnx_p, voices_p = ensure_kokoro_models()
    assert Path(onnx_p).exists() and Path(voices_p).exists()


def test_reference_scanner_frame_extraction_and_manual_override(tmp_path: Path):
    clips_dir = tmp_path / "clips"
    analysis_dir = tmp_path / "analysis"
    _make_sample_clip(clips_dir / "Zelva" / "sample_one.mp4", duration_s=2.0)
    _make_sample_clip(clips_dir / "Ricks Clips" / "stick_sample.mp4", duration_s=2.0)

    summary = analyze_reference_channels(
        clips_root=clips_dir,
        analysis_root=analysis_dir,
        frames_per_clip=3,
        provider=_MockVisionProvider(),
    )
    assert "zelva" in summary
    assert "ricks-clips" in summary
    assert summary["zelva"]["frame_count"] == 3

    zelva_dir = analysis_dir / "zelva"
    for fname in ("style_bible.json", "style_bible.md", "visual_analysis.json", "reference_metadata.json"):
        assert (zelva_dir / fname).exists()
    assert len(list((zelva_dir / "representative_frames").glob("*.jpg"))) == 3

    # Manual review & override persistence across re-scans
    updated = update_style_bible(
        "zelva",
        {"lighting_mood": "golden_volumetric_custom", "character_style": "voxel_pixel"},
        analysis_root=analysis_dir,
    )
    assert updated["lighting_mood"] == "golden_volumetric_custom"

    reloaded = load_style_bible("zelva", analysis_root=analysis_dir)
    assert reloaded["character_style"] == "voxel_pixel"

    rescan = analyze_reference_channels(
        clips_root=clips_dir,
        analysis_root=analysis_dir,
        frames_per_clip=2,
        provider=_MockVisionProvider(),
    )
    assert rescan["zelva"]["character_style"] == "voxel_pixel"
    assert len(list_style_bibles(analysis_dir)) == 2


def test_cinematic_planner_creates_all_stage_artifacts(tmp_path: Path):
    bibles_root = CONFIG.reference_analysis_dir
    proj = plan_cinematic_project(
        idea="Why deep ocean submarines use cylindrical pressure hulls",
        reference_channel="Zack D. Films" if (bibles_root / "zack-d-films").exists() else "Zelva",
        target_duration_s=14.0,
        output_root=tmp_path / "cinematic_out",
    )
    pdir = Path(proj.project_dir)
    for fname in (
        "01_idea_research.json",
        "02_script_storyboard.json",
        "03_characters.json",
        "04_environments.json",
        "05_scene_manifest.json",
        "cinematic_project.json",
    ):
        assert (pdir / fname).exists(), f"Missing stage file: {fname}"
    assert len(proj.scenes) >= 5
    assert len(proj.characters) >= 1
    assert not proj.approved_for_final


def test_threejs_character_archetypes_load_in_browser():
    from playwright.sync_api import sync_playwright
    from studio.cinematic.renderer import _start_static_server

    server, port = _start_static_server(CONFIG.web_cinematic_dir)
    try:
        with sync_playwright() as pw:
            launch_args = ["--use-gl=angle", "--use-angle=d3d11", "--enable-webgl", "--ignore-gpu-blocklist"]
            try:
                browser = pw.chromium.launch(headless=True, channel="chrome", args=launch_args)
            except Exception:
                browser = pw.chromium.launch(headless=True, args=launch_args)
            page = browser.new_page(viewport={"width": 360, "height": 640})
            page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="domcontentloaded")
            page.wait_for_function("() => typeof window.initCinematicShow === 'function'", timeout=15000)

            test_payload = {
                "project": {
                    "project_id": "test-rigs",
                    "title": "Rig Test",
                    "reference_channel": "Test",
                    "target_duration_s": 8.0,
                    "characters": [
                        {"character_id": "c1", "name": "A", "role": "Hero", "archetype": "cinematic_stylized", "accessory": "hard_hat"},
                        {"character_id": "c2", "name": "B", "role": "Side", "archetype": "stickman_3d", "accessory": "captain_hat"},
                        {"character_id": "c3", "name": "C", "role": "Voxel", "archetype": "voxel_pixel", "accessory": "visor"},
                        {"character_id": "c4", "name": "D", "role": "GLB", "archetype": "glb_custom", "glb_path": "nonexistent.glb"},
                    ],
                    "environments": [
                        {"environment_id": "e1", "name": "Stage", "setting_type": "factory_machine", "props": [{"prop_id": "p1", "name": "Gear", "geometry": "gear", "color": "#f59e0b", "spin_speed": 1.2}]}
                    ],
                    "scenes": [
                        {
                            "scene_id": "scene_01",
                            "beat_index": 0,
                            "role": "hook",
                            "duration": 4.0,
                            "start_s": 0.0,
                            "end_s": 4.0,
                            "environment_id": "e1",
                            "characters": ["c1", "c2", "c3", "c4"],
                            "actions": [
                                {"character_id": "c1", "action": "walk", "position": [-0.8, 0, 0], "yaw_deg": 0},
                                {"character_id": "c2", "action": "point", "position": [0.0, 0, 0], "yaw_deg": 0},
                                {"character_id": "c3", "action": "react_shock", "position": [0.8, 0, 0], "yaw_deg": 0},
                                {"character_id": "c4", "action": "build_operate", "position": [0.0, 0, -1.0], "yaw_deg": 0},
                            ],
                            "camera": {"shot_type": "establishing_wide", "movement": "orbit_left", "fov": 45, "start_pos": [0, 2.2, 5.8], "end_pos": [0.4, 2.0, 4.6], "look_at": [0, 1.3, 0]},
                            "lighting": {"mood": "dramatic_rim", "key_color": "#FFF4E0", "key_intensity": 2.4, "fill_color": "#38BDF8", "fill_intensity": 0.9, "rim_color": "#F59E0B", "rim_intensity": 1.8, "ambient_intensity": 0.55},
                            "narration": "Testing all character archetypes in 3D.",
                            "visual_description": "Test",
                            "sound_effects": "whoosh",
                            "sfx_cue": "whoosh",
                            "transition": "cut",
                        }
                    ],
                },
                "timing": {"chunks": []},
            }
            res = page.evaluate("async (p) => await window.initCinematicShow(p)", test_payload)
            assert res["ok"] is True
            assert res["characters"] == 4
            assert res["environments"] == 1
            step = page.evaluate("() => window.renderCinematicAt(1.5)")
            assert step["ok"] is True
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_cinematic_preview_gate_end_to_end_and_qc(tmp_path: Path):
    proj = plan_cinematic_project(
        idea="Why neon signs glow inside sealed glass tubes",
        reference_channel="Zelva",
        target_duration_s=9.0,
        output_root=tmp_path / "cinematic_e2e",
    )

    # Final render blocked until preview approved unless allow_unapproved_final=True
    with pytest.raises(RuntimeError, match="Preview approval required"):
        render_cinematic_project(proj.project_dir, preview=False)

    # Fast preview render (540x960 @ 15fps)
    prev = render_cinematic_project(proj.project_dir, preview=True)
    assert prev["ok"] is True
    assert prev["width"] == 540 and prev["height"] == 960
    assert Path(prev["video_path"]).exists()

    qc_prev = run_cinematic_qc(proj.project_dir, preview=True)
    assert qc_prev["passed"] is True, f"Preview QC issues: {qc_prev['issues']}"
    assert qc_prev["max_motion_delta"] > 0.25

    approve_cinematic_project(proj.project_dir, True)
    fin = render_cinematic_project(proj.project_dir, preview=False)
    assert fin["width"] == 1080 and fin["height"] == 1920 and fin["fps"] == 30

    qc_fin = run_cinematic_qc(proj.project_dir, preview=False)
    assert qc_fin["passed"] is True, f"Final QC issues: {qc_fin['issues']}"
    assert qc_fin["probe"]["video_codec"] == "h264"
    assert qc_fin["probe"]["audio_codec"] == "aac"
    assert Path(qc_fin["qc_sheet_path"]).exists()

    # Negative QC test: replace final_3d.mp4 with static black silent clip -> QC MUST fail
    subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=540x960:r=15:d=3",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            "3",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(Path(proj.project_dir) / "final_3d.mp4"),
        ],
        check=True,
    )
    qc_bad = run_cinematic_qc(proj.project_dir, preview=False)
    assert qc_bad["passed"] is False
    joined = " | ".join(qc_bad["issues"])
    assert "Black/blank frame" in joined or "Expected resolution" in joined


def test_dashboard_mode_b_api_and_overview(tmp_path: Path):
    db_path = tmp_path / "dash_test.db"
    out_dir = tmp_path / "dash_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    server, controller = create_dashboard_server(host="127.0.0.1", port=0, db_path=db_path, output_dir=out_dir)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # 1. Plan Mode B project via dashboard endpoint
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/cinematic/plan",
            data=json.dumps({"idea": "Why airplane cabins are pressurized", "reference_channel": "Ricks Clips", "target_duration_s": 12}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            plan_data = json.loads(resp.read().decode("utf-8"))
        pid = plan_data["project_id"]
        assert len(plan_data["scenes"]) >= 5

        # 2. Approve via dashboard endpoint
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/cinematic/approve",
            data=json.dumps({"project_id": pid, "approved": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req2, timeout=10) as resp2:
            app_data = json.loads(resp2.read().decode("utf-8"))
        assert app_data["approved_for_final"] is True

        # 3. Overview lists both production_mode='cinematic_3d' and cinematic_styles
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/overview", timeout=10) as ov_resp:
            ov = json.loads(ov_resp.read().decode("utf-8"))
        assert any(p["concept_id"] == pid and p["production_mode"] == "cinematic_3d" for p in ov["productions"])
    finally:
        server.shutdown()
        server.server_close()
