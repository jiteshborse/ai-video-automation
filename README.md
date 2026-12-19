# AI Shorts Studio

Dual-mode, zero-paid-API platform for producing faceless vertical **YouTube Shorts** and **Instagram Reels** (`1080x1920`, `9:16`, H.264 + AAC) with local Kokoro TTS voiceovers, `faster-whisper` word-level karaoke captions, SQLite deduplication, a web studio dashboard, and manual YouTube / Instagram publishing controls.

---

## Core Capabilities

### Two Production Modes
1. **Mode A — Classic AI Shorts (`ai_shorts`)**
   - Five content categories: **Strange History**, **Science Explained**, **Mysteries**, **Business Stories**, and **Survival Scenarios**.
   - Five visual templates: `Tall Tale 3D`, `Deep Dive 3D`, `Night File 3D`, `GeoGlobe Map 3D`, and `ZackD X-Ray 3D` (`web_scenes/`).
   - 60–70 word scripts generating 25–30s narrated vertical Shorts with Wikipedia research source tracking and SQLite similarity deduplication (`content_history.db`).
2. **Mode B — Cinematic 3D Animation Engine (`cinematic_3d`)**
   - **Reference Channel Analyzer (`src/studio/cinematic/analyzer.py`)**: Scans inspiration clips under `D:\reference clips\<channel>\`, extracts metadata/frames, and builds channel Style Bibles (`style_bible.json`, `style_bible.md`, `visual_analysis.json`, `reference_metadata.json`) using a pluggable `VisionAnalyzerProvider`.
   - **Modular Stage Pipeline (`src/studio/cinematic/planner.py`)**: Outputs `01_idea_research.json` through `05_scene_manifest.json` + `cinematic_project.json` with persistent character rigs (`cinematic_stylized`, `stickman_3d`, `voxel_pixel`, `glb_custom`), 7 procedural 3D environments, 12 camera movements, and 3-point lighting.
   - **Three.js WebGL2 PBR Renderer (`web_cinematic/` + `src/studio/cinematic/renderer.py`)**: Supports fast `540x960 @ 15fps` previews and preview-gated `1080x1920 @ 30fps` final renders via headless Chromium WebGL2 + FFmpeg (`h264_nvenc` / `libx264`).
   - **Automated Quality Control (`src/studio/cinematic/qc.py`)**: Verifies assets, codecs, aspect ratio, audio sync/clipping, black frames, and frame-to-frame motion (`qc_report.json` & `qc_sheet.jpg`).

### Local Audio & Karaoke Captions (8 GB RAM Optimized)
- **Voice (`src/studio/voiceover.py`)**: Local Kokoro v1.0 ONNX (`kokoro-onnx`), loaded cleanly and released before Whisper runs.
- **Word-Level Subtitles (`src/studio/captions.py`)**: `faster-whisper` (`base.en` int8 CPU) timestamp alignment with bold white mobile-safe text, black outline, and bright yellow (`#FFE600`) active-word highlights.
- **Audio Mixing (`src/studio/audio.py`)**: Procedural/custom music beds with automatic sidechain ducking under narration plus synced SFX cues (`whoosh`, `pop`, `ding`, `riser`, `impact`, `chime`).

### Obsidian Aurora Studio Dashboard (`web_dashboard/` + `src/studio/dashboard.py`)
- Switch seamlessly between **Mode A** and **Mode B** from one UI (`http://127.0.0.1:8765`).
- Choose custom topics/ideas, categories, visual styles, reference channel styles, and video durations.
- Real-time KPIs, daily/monthly statistics charts, category breakdown, 9:16 MP4/thumbnail/storyboard sheet previewer, and automation event logs.
- **Interactive Instagram Upload Checkbox Column**: Mark or unmark every Short/Reel cleanly in the Concept History table (`publishing_queue` + `content_history` synced) and copy generated `instagram_caption.txt` bundles.
- **Manual-Only Publishing Control**: Daily automatic generation/auto-upload stays disabled by default (`scripts/disable_tasks.ps1`); click **Upload on YouTube** whenever you want to publish a finished Mode A or Mode B video with duplicate-upload protection.

---

## Project Structure

```text
AI-Shorts-Studio/
├── src/studio/
│   ├── cinematic/          # Mode B analyzer, models, planner, WebGL2 renderer, QC
│   ├── publishers/         # YouTube Data API v3 OAuth2 uploader & Instagram manual bundle
│   ├── audio.py            # Music beds, SFX cues, FFmpeg loudness ducking mixer
│   ├── automation.py       # Scheduled production & queue runner (respects pause switch)
│   ├── captions.py         # Word-level chunking, ASS subtitles & safe-zone layout
│   ├── cli.py              # CLI entrypoints (research, produce, dashboard, cinematic, ...)
│   ├── config.py           # Centralized paths, ports, models & storage overrides
│   ├── creative.py         # Storyboards, metadata & multi-signal deduplication
│   ├── dashboard.py        # HTTP dashboard API + range media streaming + /healthz
│   ├── history.py          # SQLite content_history.db, queue & publish logs
│   └── voiceover.py        # Sequential Kokoro ONNX TTS + faster-whisper alignment
├── web_dashboard/          # Obsidian Aurora glassmorphism dashboard (HTML/CSS/JS)
├── web_cinematic/          # Mode B Three.js (0.187.0) 3D character/env/camera engine
├── web_scenes/             # Mode A 2.5D HTML5 Canvas scenes
├── reference_analysis/     # Extracted channel Style Bibles (JSON + Markdown)
├── scripts/                # Windows setup, dashboard launch, enable/disable task scripts
├── docs/                   # Windows Task Scheduler & Cinematic 3D guides
├── tests/                  # Pytest unit, pipeline, QC, and Playwright dashboard tests
├── Dockerfile              # Container image (Python 3.12 + FFmpeg + Node/Three.js + Chromium)
├── render.yaml             # Render Web Service Docker blueprint
└── .env.example            # Environment variable template (never commit real .env/credentials)
```

---

## Local Setup & Usage (Windows)

```powershell
# 1. Verify environment & dependencies
powershell -ExecutionPolicy Bypass -File D:\AI-Shorts-Studio\scripts\install_setup.ps1

# 2. Launch the Dashboard UI (http://127.0.0.1:8765)
powershell -ExecutionPolicy Bypass -File D:\AI-Shorts-Studio\scripts\start_dashboard.ps1
```

### Useful CLI Commands
```powershell
# Mode A: Generate & render a Short locally (never auto-uploads)
.venv\Scripts\python.exe -m studio.cli produce --category "Science Explained" --style "Deep Dive 3D"

# Mode B: List reference styles & run a Cinematic 3D short
.venv\Scripts\python.exe -m studio.cli cinematic list-styles
.venv\Scripts\python.exe -m studio.cli cinematic run --idea "Why sailors poured oil on stormy waves" --channel "Ricks Clips" --duration 14

# Pause / Resume automation or check history
.venv\Scripts\python.exe -m studio.cli automation status
.venv\Scripts\python.exe -m studio.cli history --limit 15

# Run dashboard tests (no live YouTube uploads)
.venv\Scripts\python.exe -m pytest tests/test_dashboard.py -v
```

For full Mode B and Task Scheduler workflows, see [docs/CINEMATIC_3D_GUIDE.md](docs/CINEMATIC_3D_GUIDE.md) and [docs/WINDOWS_TASK_SCHEDULER.md](docs/WINDOWS_TASK_SCHEDULER.md).

---

## Deploying on Render (Step-by-Step)

This project includes a [Dockerfile](Dockerfile), [.dockerignore](.dockerignore), and [render.yaml](render.yaml) blueprint configured to bind `0.0.0.0:$PORT` cleanly and expose `/healthz`.

> **Important Hardware & Plan Note:**
> - **Render Free Tier (512 MB RAM, ephemeral storage)** works for running the **Dashboard UI, concept/storyboard planning (`Mode A` & `Mode B`), history browsing, and manual YouTube uploads**, but is **not enough RAM** for simultaneous Kokoro ONNX + `faster-whisper` + headless Chromium video rendering (which needs **2–4 GB RAM** on Render `Standard` or `Pro`) and resets local files on every redeploy unless a persistent disk is attached.
> - **Recommended for full rendering on Render:** Use `Standard` (`2 GB RAM` / `1 CPU`) or `Pro` (`4 GB RAM`) with a Render **Persistent Disk** mounted at `/var/data`.

### Step 1: Prepare Credentials Safely (Never Commit Secrets)
Keep `.env` and `credentials/` out of Git. For YouTube uploading from Render, store the contents or path via Render Secret Files.

### Step 2: Create the Web Service on Render
1. Log in to **https://dashboard.render.com** and click **New +** → **Web Service**.
2. Connect your GitHub repository: **`jiteshborse/ai-video-automation`** (`main` branch).
3. Configure the service:
   - **Language / Environment:** `Docker` (Render automatically detects `Dockerfile` / `render.yaml`).
   - **Region:** Choose nearest region (e.g., `Singapore` for IST).
   - **Instance Type:**
     - `Free` ($0/mo) for dashboard UI + planning/metadata tests only.
     - `Standard` ($25/mo, 2 GB RAM) or `Pro` (4 GB RAM) if rendering MP4 videos directly in the cloud.
   - **Health Check Path:** `/healthz`.

### Step 3: Set Environment Variables (Render → Environment)
Add these environment variables:
- `HOST` = `0.0.0.0`
- `VISION_PROVIDER` = `heuristic`
- `ENABLE_OLLAMA` = `false`
- `YOUTUBE_DEFAULT_PRIVACY` = `private` (or `public` / `unlisted`)
- *(Only if you attached a Persistent Disk mounted at `/var/data`)*:
  - `STUDIO_STORAGE_ROOT` = `/var/data`

### Step 4: Upload YouTube OAuth Credentials as Render Secret Files
Render Secret Files are automatically mounted read-only at `/etc/secrets/<filename>`, and `src/studio/publishers/youtube.py` auto-discovers `/etc/secrets/` and safely writes refreshed access tokens to writable storage (`CONFIG.credentials_dir` / temp) so refreshes never fail on read-only mounts:
1. On your Windows PC, open these two files (keep them private, never push to Git):
   - `D:\AI-Shorts-Studio\credentials\youtube_client_secrets.json`
   - `D:\AI-Shorts-Studio\credentials\youtube_token.json`
2. In Render → **Environment** → **Secret Files**, click **Add Secret File** twice:
   - **Filename:** `youtube_client_secrets.json` → paste contents of `D:\AI-Shorts-Studio\credentials\youtube_client_secrets.json`
   - **Filename:** `youtube_token.json` → paste contents of `D:\AI-Shorts-Studio\credentials\youtube_token.json`
3. *(Optional)* Explicit environment variables if you prefer explicit paths (auto-detected even if omitted):
   - `YOUTUBE_CLIENT_SECRETS_PATH` = `/etc/secrets/youtube_client_secrets.json`
   - `YOUTUBE_TOKEN_PATH` = `/etc/secrets/youtube_token.json`

### Step 5: Deploy & Verify
1. Click **Create Web Service** (first Docker build takes ~5–8 minutes because it installs FFmpeg, Three.js, Python dependencies, and Playwright Chromium).
2. Wait for `Your service is live` and `/healthz` returning `{"status": "ok"}`.
3. Open your Render URL (`https://<your-service>.onrender.com`) to access the Obsidian Aurora dashboard.
