"""Mode B Cinematic 3D audio production and Three.js WebGL2 + FFmpeg renderer."""

from __future__ import annotations

import functools
import json
import mimetypes
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from studio.audio import mix_audio_track
from studio.captions import save_caption_artifacts
from studio.cinematic.models import CinematicProject
from studio.config import CONFIG
from studio.video import _pick_video_encoder, probe_video
from studio.voiceover import generate_voiceover


class _QuietHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "application/javascript",
        ".mjs": "application/javascript",
        ".json": "application/json",
        ".css": "text/css",
        ".html": "text/html",
        ".glb": "model/gltf-binary",
        ".gltf": "model/gltf+json",
    }

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


def _start_static_server(root_dir: Path) -> tuple[ThreadingHTTPServer, int]:
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("model/gltf-binary", ".glb")
    handler = functools.partial(_QuietHandler, directory=str(root_dir))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def load_cinematic_project(project_dir: Path | str) -> CinematicProject:
    pdir = Path(project_dir)
    proj_path = pdir / "cinematic_project.json"
    if not proj_path.exists():
        raise FileNotFoundError(f"Missing cinematic_project.json in {pdir}")
    return CinematicProject.model_validate_json(proj_path.read_text(encoding="utf-8"))


def save_cinematic_project(project: CinematicProject) -> Path:
    pdir = Path(project.project_dir)
    pdir.mkdir(parents=True, exist_ok=True)
    proj_path = pdir / "cinematic_project.json"
    proj_path.write_text(project.model_dump_json(indent=2), encoding="utf-8")
    (pdir / "05_scene_manifest.json").write_text(
        json.dumps([s.model_dump() for s in project.scenes], indent=2),
        encoding="utf-8",
    )
    return proj_path


def approve_cinematic_project(project_dir: Path | str, approved: bool = True) -> CinematicProject:
    project = load_cinematic_project(project_dir)
    project.approved_for_final = approved
    project.production_status = "approved" if approved else "preview_rejected"
    save_cinematic_project(project)
    return project


def prepare_cinematic_audio(
    project: CinematicProject,
    force: bool = False,
) -> tuple[CinematicProject, Path, dict, dict]:
    """Generate Kokoro voiceover, Whisper word timestamps, captions, and ducked mix."""
    out_dir = Path(project.project_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    vo_wav = out_dir / "vo.wav"
    timing_path = out_dir / "vo_timing.json"
    chunks_path = out_dir / "captions_chunks.json"
    mixed_audio = out_dir / "mixed_audio.wav"

    min_dur = max(6.5, float(project.target_duration_s) - 2.5)
    max_dur = min(65.0, float(project.target_duration_s) + 3.0)

    if force or not (vo_wav.exists() and timing_path.exists()):
        timing_payload = generate_voiceover(
            project,  # type: ignore[arg-type]
            out_dir=out_dir,
            voice=project.voice,
            speed=project.speed,
            min_duration_s=min_dur,
            max_duration_s=max_dur,
        )
        chunks_path, _ = save_caption_artifacts(timing_payload, out_dir)
        mix_audio_track(
            vo_wav=vo_wav,
            scenes=project.scenes,
            music_mood=project.music_mood,
            duration_s=float(timing_payload["duration_s"]),
            out_audio_path=mixed_audio,
            timing_payload=timing_payload,
        )
        project.production_status = "audio_ready"
        save_cinematic_project(project)
    else:
        timing_payload = json.loads(timing_path.read_text(encoding="utf-8"))
        if not chunks_path.exists():
            chunks_path, _ = save_caption_artifacts(timing_payload, out_dir)
        if not mixed_audio.exists():
            mix_audio_track(
                vo_wav=vo_wav,
                scenes=project.scenes,
                music_mood=project.music_mood,
                duration_s=float(timing_payload["duration_s"]),
                out_audio_path=mixed_audio,
                timing_payload=timing_payload,
            )

    captions_payload = json.loads(chunks_path.read_text(encoding="utf-8"))
    if isinstance(captions_payload, list):
        captions_payload = {"chunks": captions_payload}
    return project, mixed_audio, timing_payload, captions_payload


def render_cinematic_project(
    project_or_dir: CinematicProject | Path | str,
    preview: bool = False,
    force_audio: bool = False,
    allow_unapproved_final: bool = False,
) -> dict:
    """Render Mode B Cinematic 3D MP4 using Three.js WebGL2 (Playwright) + FFmpeg."""
    from playwright.sync_api import sync_playwright

    project = (
        project_or_dir
        if isinstance(project_or_dir, CinematicProject)
        else load_cinematic_project(project_or_dir)
    )

    if not preview and not project.approved_for_final and not allow_unapproved_final:
        raise RuntimeError(
            "Preview approval required before final 1080x1920 render. "
            "Approve preview first or pass allow_unapproved_final=True."
        )

    out_dir = Path(project.project_dir)
    project, mixed_audio, timing_payload, captions_payload = prepare_cinematic_audio(
        project, force=force_audio
    )

    duration_s = float(timing_payload["duration_s"])
    width, height = (540, 960) if preview else (CONFIG.width, CONFIG.height)
    fps = 15 if preview else CONFIG.fps
    total_frames = max(1, int(round(duration_s * fps)))
    out_mp4 = out_dir / ("preview_3d.mp4" if preview else "final_3d.mp4")

    if not CONFIG.web_cinematic_dir.exists():
        raise FileNotFoundError(f"Missing Three.js engine directory: {CONFIG.web_cinematic_dir}")

    server, port = _start_static_server(CONFIG.web_cinematic_dir)
    encoder_flags = _pick_video_encoder(fast=preview)
    cmd = [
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
        str(mixed_audio),
        *encoder_flags,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "44100",
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    pw = None
    browser = None
    init_info: dict = {}
    try:
        pw = sync_playwright().start()
        launch_args = [
            "--use-gl=angle",
            "--use-angle=d3d11",
            "--enable-webgl",
            "--ignore-gpu-blocklist",
            "--disable-dev-shm-usage",
        ]
        try:
            browser = pw.chromium.launch(headless=True, channel="chrome", args=launch_args)
        except Exception:
            browser = pw.chromium.launch(headless=True, args=launch_args)

        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page_errors: list[str] = []
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        url = f"http://127.0.0.1:{port}/index.html"
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_function("() => typeof window.initCinematicShow === 'function'", timeout=15000)

        init_info = page.evaluate(
            "async (payload) => await window.initCinematicShow(payload)",
            {"project": project.model_dump(), "timing": captions_payload},
        )
        if not init_info or not init_info.get("ok"):
            raise RuntimeError(f"Three.js init failed: {init_info} errors={page_errors}")

        for idx in range(total_frames):
            t_sec = idx / fps
            page.evaluate("(t) => window.renderCinematicAt(t)", t_sec)
            jpg_bytes = page.screenshot(type="jpeg", quality=88 if preview else 94)
            assert proc.stdin is not None
            proc.stdin.write(jpg_bytes)

        if proc.stdin:
            proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait(timeout=120)
        if rc != 0:
            raise RuntimeError(f"FFmpeg encode failed (rc={rc}): {stderr_out}")
        if page_errors:
            raise RuntimeError(f"Browser JS errors during render: {page_errors[:3]}")
    finally:
        if proc.poll() is None:
            proc.kill()
        if browser is not None:
            browser.close()
        if pw is not None:
            pw.stop()
        server.shutdown()
        server.server_close()

    # Export still thumbnail from ~25% timestamp
    thumb_path = out_dir / "thumbnail_3d.jpg"
    subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{min(max(0.5, duration_s * 0.25), max(0.5, duration_s - 0.5)):.2f}",
            "-i",
            str(out_mp4),
            "-vframes",
            "1",
            "-q:v",
            "2",
            str(thumb_path),
        ],
        check=True,
    )

    project.production_status = "preview_rendered" if preview else "final_rendered"
    save_cinematic_project(project)

    probe = probe_video(out_mp4)
    return {
        "ok": True,
        "preview": preview,
        "video_path": str(out_mp4),
        "thumbnail_path": str(thumb_path),
        "mixed_audio_path": str(mixed_audio),
        "vo_wav_path": str(out_dir / "vo.wav"),
        "width": width,
        "height": height,
        "fps": fps,
        "duration_s": round(duration_s, 3),
        "total_frames": total_frames,
        "webgl_renderer": init_info.get("webglRenderer", ""),
        "probe": probe,
    }
