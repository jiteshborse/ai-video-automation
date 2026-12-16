# AI Shorts Studio — Dual-Mode Platform & Cinematic 3D Guide

## Overview

AI Shorts Studio supports **two independent production modes** on Windows (tested on Intel i5-10300H, 8 GB RAM, NVIDIA GTX 1650 Ti 4 GB VRAM, zero paid APIs):

1. **Mode A (`ai_shorts`) — Classic AI Shorts Pipeline**:
   - Automated daily research (`content_history.db`), 60–70w 25–30s scripts, 2.5D Canvas/Playwright scenes, Kokoro v1.0 ONNX TTS, `faster-whisper` karaoke alignment, ducked audio/SFX mix, YouTube Data API v3 scheduler (`09:00` produce / `14:30` publish `Asia/Kolkata`), and manual Instagram export.
2. **Mode B (`cinematic_3d`) — Cinematic 3D Animation Engine**:
   - Reference Channel Analysis (`D:\reference clips`) → structured Style Bibles (`style_bible.json`, `style_bible.md`, `visual_analysis.json`, `reference_metadata.json`, `representative_frames/`).
   - Stage-by-stage 3D production (`IDEA → RESEARCH → SCRIPT → STORYBOARD → CHARACTERS → ENVIRONMENTS → SCENE MANIFEST → KOKORO VO & WHISPER → THREE.JS WEBGL2 PBR RENDER → AUTOMATED QC → FINAL 9:16 MP4`).

---

## Architecture Selection & Hardware Rationale

After evaluating Blender headless cycles/eevee, Three.js WebGL2, and existing Node/Python tools for an **8 GB RAM + 4 GB VRAM Windows 11 laptop**:
- **Primary 3D Engine:** Local **Three.js (`0.187.0`) WebGL2** executed inside Chromium/Playwright with Direct3D11 ANGLE GPU acceleration, `PMREMGenerator` + `RoomEnvironment` PBR lighting, `PCFSoftShadowMap`, `ACESFilmicToneMapping`, articulated 3D skeletons (`cinematic_stylized`, `stickman_3d`, `voxel_pixel`, `glb_custom` via `GLTFLoader`), 7 procedural 3D environments, 12 camera movements, and 2D safe-zone yellow karaoke captions.
- **Encoding & Mixing:** Existing `bin/ffmpeg.exe` + `ffprobe.exe` (uses `h264_nvenc` on GTX 1650 Ti with automatic `libx264` fallback) and `aac` audio.
- **Sequential Model Loading:** Kokoro ONNX is unloaded (`gc.collect()`) before `faster-whisper` runs, keeping peak RAM well below 8 GB.

---

## Installation & Setup (Windows)

Run the idempotent setup verification & installer script from `D:\AI-Shorts-Studio`:

```powershell
powershell -ExecutionPolicy Bypass -File D:\AI-Shorts-Studio\scripts\install_setup.ps1
```

Manual steps if setting up fresh:
1. Create `.venv` (Python 3.11+) and install dependencies (`pip install -e .`).
2. Ensure `bin\ffmpeg.exe` and `bin\ffprobe.exe` are installed.
3. Install Node dependencies for Mode B 3D rendering:
   ```powershell
   cd D:\AI-Shorts-Studio\web_cinematic
   npm install
   ```
4. Copy `.env.example` to `.env` if you don't already have `.env` configured (never overwrite an existing `.env` or `credentials\` folder).

### Optional Blender Setup (For Custom `.glb` Assets)
If you want to export custom rigged 3D characters from Blender into Mode B:
1. Install Blender 4.x+ from blender.org.
2. Set `OPTIONAL_BLENDER_EXE=C:\Program Files\Blender Foundation\Blender 4.2\blender.exe` in `.env`.
3. Export custom characters as `.glb` (`glTF Binary`, Y-up) and reference the path in a character's `glb_path` field with `archetype="glb_custom"`.

---

## Reference Video Organization

Place inspiration channels under `D:\reference clips\<Channel Name>\*.mp4` (or `.mov`, `.mkv`, `.webm`):

```
D:\reference clips\
  Zelva\
  Ricks Clips\
  Zack D. Films\
  pixelate past\
  Engineered Within\
```

Scan channels & generate Style Bibles:
```powershell
.venv\Scripts\python.exe -m studio.cli analyze-refs --frames 6
```

Manually review or override an extracted channel Style Bible:
```powershell
.venv\Scripts\python.exe -m studio.cli analyze-refs --override-channel zelva --character-style cinematic_stylized --lighting-mood sunlit_contrast
```

---

## Mode B CLI Usage

1. **List extracted channel Style Bibles:**
   ```powershell
   .venv\Scripts\python.exe -m studio.cli cinematic list-styles
   ```
2. **Plan only (creates `01_idea_research.json` .. `05_scene_manifest.json` + `cinematic_project.json`):**
   ```powershell
   .venv\Scripts\python.exe -m studio.cli cinematic plan --idea "Why submarines have rounded hulls" --channel "Zack D. Films" --duration 26
   ```
3. **Render fast `540x960 @ 15fps` Preview + Preview QC:**
   ```powershell
   .venv\Scripts\python.exe -m studio.cli cinematic preview --project-dir "D:\AI-Shorts-Studio\output\cinematic\YYYY-MM-DD\<project_id>"
   ```
4. **Approve & Render final `1080x1920 @ 30fps` MP4 + QC:**
   ```powershell
   .venv\Scripts\python.exe -m studio.cli cinematic approve --project-dir "..."
   .venv\Scripts\python.exe -m studio.cli cinematic render --project-dir "..."
   ```
5. **Run full end-to-end Mode B pipeline (plan → preview → QC → approve → final 1080x1920 → QC):**
   ```powershell
   .venv\Scripts\python.exe -m studio.cli cinematic run --idea "Why sailors poured oil on stormy waves" --channel "Ricks Clips" --duration 14
   ```

---

## Dashboard Usage

Start the local dashboard (`http://127.0.0.1:8765`):
```powershell
powershell -ExecutionPolicy Bypass -File D:\AI-Shorts-Studio\scripts\start_dashboard.ps1
```
- Switch between **Mode A: AI Shorts** and **Mode B: Cinematic 3D** in the top panel.
- In **Mode B**: enter your video idea, pick any analyzed reference channel style, choose target duration (`12s` demo to `35s`), click **Plan Script, Characters & Scenes**, preview `preview_3d.mp4`, inspect the **Characters, Scenes & QC** summary + `qc_sheet.jpg`, click **Approve Selected** or **Regenerate Scenes**, and **Render Final 3D MP4**.

---

## Troubleshooting

- **WebGL error in Playwright Chromium:** Ensure `--use-gl=angle --use-angle=d3d11 --enable-webgl` are supported by your Windows display driver and Chrome/Edge is up to date.
- **Vision provider note:** By default `VISION_PROVIDER=heuristic` analyzes HSV brightness, contrast, saturation, edge detail, dominant colors, and motion deltas locally with Pillow/NumPy at zero extra RAM. Set `VISION_PROVIDER=ollama` if you run a local vision model (`llava:7b`) via Ollama.
- **Resource Accessibility Notes:** Several external GitHub/Google Docs links referenced in setup instructions are used purely as architectural pattern references; Mode B runs 100% locally without external cloud runtime dependencies or paid APIs.
