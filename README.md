# AI Shorts Studio

Local, zero-paid-API faceless YouTube Shorts & Instagram Reels production pipeline for Windows.

## Quick Start

```powershell
# 1. Produce a new unique 25-30s 1080x1920 MP4 (never uploads automatically)
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli produce

# Optional filters:
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli produce --pillar hidden_science --voice af_heart
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli produce --topic "how lithium batteries age"

# 2. View content history (deduplicated in data/history.db)
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli history

# 3. Publishing (dry-run by default; requires --confirm-publish to upload)
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli publish output\<concept_id> --platform all
```

Note: Run commands with `PYTHONPATH=D:\AI-Shorts-Studio\src` (or `pip install -e . --no-build-isolation --no-deps`).

## Architecture
- `src/studio/creative.py` & `src/studio/history.py`: Non-duplicate concept, 25–30s script, and YT/IG metadata engine with SQLite history tracking.
- `src/studio/voiceover.py`: Local Kokoro-82M ONNX TTS + `faster-whisper` (`base.en` int8) word-level alignment.
- `src/studio/audio.py`: Procedural royalty-free SFX & music stems (or custom files in `assets/music/` and `assets/sfx/`) mixed via FFmpeg.
- `web_scenes/` & `src/studio/video.py`: Deterministic 1080x1920 @ 30fps HTML5 Canvas/vector scene renderer via installed Chrome/Edge + FFmpeg (`h264_nvenc` / `libx264`).
- `src/studio/publishers/`: Dry-run-first YouTube Data API v3 & Instagram Graph API integrations.
