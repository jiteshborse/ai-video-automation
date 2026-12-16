"""Stage 1 Gate: verify FFmpeg, Python dependencies, and headless browser launch."""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.config import CONFIG


def test_ffmpeg_and_ffprobe():
    ff = subprocess.run([CONFIG.ffmpeg_bin, "-version"], capture_output=True, text=True, check=True)
    assert "ffmpeg version" in ff.stdout.lower()
    fp = subprocess.run([CONFIG.ffprobe_bin, "-version"], capture_output=True, text=True, check=True)
    assert "ffprobe version" in fp.stdout.lower()


def test_core_imports():
    import faster_whisper  # noqa: F401
    import kokoro_onnx  # noqa: F401
    import playwright.sync_api  # noqa: F401
    import pydantic  # noqa: F401
    import scipy  # noqa: F401
    import soundfile  # noqa: F401
    from PIL import Image  # noqa: F401


def test_browser_render_smoke():
    from playwright.sync_api import sync_playwright

    channel, exe = CONFIG.browser_executable()
    assert exe is not None, "Expected Chrome or Edge installed on Windows"
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe, headless=True)
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.set_content("<body style='margin:0;background:#111'><canvas id='c' width='1080' height='1920'></canvas></body>")
        size = page.evaluate("() => [document.getElementById('c').width, document.getElementById('c').height]")
        assert size == [1080, 1920]
        browser.close()
