"""Tests for local automation dashboard APIs, media streaming, security, and UI rendering."""

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.config import CONFIG
from studio.creative import generate_daily_concept
from studio.dashboard import create_dashboard_server
from studio.history import HistoryStore


def _make_sample_media(prod_dir: Path) -> None:
    subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=1080x1920:rate=30:d=26",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=26",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            str(prod_dir / "final_short.mp4"),
        ],
        check=True,
    )
    subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            "1.0",
            "-i",
            str(prod_dir / "final_short.mp4"),
            "-frames:v",
            "1",
            str(prod_dir / "thumbnail.jpg"),
        ],
        check=True,
    )


def test_dashboard_api_media_and_ui(tmp_path: Path):
    db_path = tmp_path / "content_history.db"
    out_root = tmp_path / "output"
    store = HistoryStore(db_path)

    # Seed 2 productions: 1 published with YouTube URL, 1 failed with upload error message
    pkg1 = generate_daily_concept(
        history=store,
        category="Science Explained",
        topic_hint="gps-einstein-relativity",
        output_root=out_root,
        record=True,
        save_files=True,
    )
    dir1 = Path(pkg1.dated_folder)
    _make_sample_media(dir1)
    (dir1 / "instagram_caption.txt").write_text(pkg1.metadata.instagram_caption, encoding="utf-8")
    (dir1 / "production_report.json").write_text(
        json.dumps({"duration_s": 26.5, "visual_style": "Deep Dive 3D"}), encoding="utf-8"
    )
    store.enqueue_video(
        pkg1.concept_id,
        pkg1.topic_slug,
        pkg1.fingerprint,
        "idem-1",
        str(dir1 / "final_short.mp4"),
        str(dir1),
        "2026-12-11T14:30:00+05:30",
        str(dir1 / "instagram_caption.txt"),
    )
    store.mark_youtube_success(pkg1.concept_id, "YT_OK_101", "https://www.youtube.com/shorts/YT_OK_101", dry_run=False)

    pkg2 = generate_daily_concept(
        history=store,
        category="Mysteries",
        topic_hint="voynich-manuscript-cipher",
        output_root=out_root,
        record=True,
        save_files=True,
    )
    dir2 = Path(pkg2.dated_folder)
    (dir2 / "instagram_caption.txt").write_text(pkg2.metadata.instagram_caption, encoding="utf-8")
    store.enqueue_video(
        pkg2.concept_id,
        pkg2.topic_slug,
        pkg2.fingerprint,
        "idem-2",
        str(dir2 / "final_short.mp4"),
        str(dir2),
        "2026-12-11T14:30:00+05:30",
        str(dir2 / "instagram_caption.txt"),
    )
    store.mark_youtube_failed(pkg2.concept_id, "Simulated quotaExceeded upload error")

    server, controller = create_dashboard_server(host="127.0.0.1", port=0, db_path=db_path, output_dir=out_root)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. Overview JSON & Stats
        overview = json.loads(urllib.request.urlopen(f"{base}/api/overview").read().decode("utf-8"))
        assert overview["kpis"]["videos_generated"] == 2
        assert overview["kpis"]["successfully_published"] == 1
        assert overview["kpis"]["failed_uploads"] == 1
        assert len(overview["stats"]["daily"]) >= 1
        assert len(overview["stats"]["monthly"]) >= 1
        by_cid = {p["concept_id"]: p for p in overview["productions"]}
        assert by_cid[pkg1.concept_id]["youtube_url"] == "https://www.youtube.com/shorts/YT_OK_101"
        assert by_cid[pkg1.concept_id]["duration_s"] == 26.5
        assert "quotaExceeded" in by_cid[pkg2.concept_id]["last_error"]

        # 2. Thumbnail + MP4 Range streaming
        thumb_resp = urllib.request.urlopen(f"{base}/media/{pkg1.concept_id}/thumbnail.jpg")
        assert thumb_resp.status == 200
        assert len(thumb_resp.read()) > 1000

        req_range = urllib.request.Request(
            f"{base}/media/{pkg1.concept_id}/final_short.mp4", headers={"Range": "bytes=0-1023"}
        )
        mp4_resp = urllib.request.urlopen(req_range)
        assert mp4_resp.status == 206
        assert len(mp4_resp.read()) == 1024

        # 3. Security: forbid non-allowlisted files
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base}/media/{pkg1.concept_id}/concept_package.json")
        assert exc_info.value.code == 403

        # 4. Pause / Resume & Mark IG posted actions
        for action in ("pause", "resume"):
            req = urllib.request.Request(
                f"{base}/api/actions/{action}",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            res = json.loads(urllib.request.urlopen(req).read().decode("utf-8"))
            assert res["status"] in ("paused", "resumed")

        ig_req = urllib.request.Request(
            f"{base}/api/actions/mark-ig-posted",
            data=json.dumps({"concept_id": pkg1.concept_id, "posted": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        ig_res = json.loads(urllib.request.urlopen(ig_req).read().decode("utf-8"))
        assert ig_res["instagram_status"] == "posted_manual"
        assert ig_res["instagram_uploaded"] is True

        # Also verify unchecking / unmarking IG upload state persists cleanly
        ig_unmark_req = urllib.request.Request(
            f"{base}/api/actions/mark-ig-posted",
            data=json.dumps({"concept_id": pkg1.concept_id, "posted": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        ig_unmark = json.loads(urllib.request.urlopen(ig_unmark_req).read().decode("utf-8"))
        assert ig_unmark["instagram_status"] == "manual_ready"
        assert ig_unmark["instagram_uploaded"] is False

        # Re-mark pkg1 so UI starts with 1 checked and 1 unchecked row
        urllib.request.urlopen(
            urllib.request.Request(
                f"{base}/api/actions/mark-ig-posted",
                data=json.dumps({"concept_id": pkg1.concept_id, "posted": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        )

        # 4b. Upload-selected guards: blocks already published (409) & incomplete video (400)
        dup_code, dup_body = controller.upload_selected_to_youtube(pkg1.concept_id)
        assert dup_code == 409
        assert "Duplicate upload blocked" in dup_body["error"]

        inc_code, inc_body = controller.upload_selected_to_youtube(pkg2.concept_id)
        assert inc_code == 400
        assert "Cannot upload incomplete video" in inc_body["error"]

        # Also verify HTTP /api/actions/upload-selected returns 400 cleanly on incomplete video
        up_req = urllib.request.Request(
            f"{base}/api/actions/upload-selected",
            data=json.dumps({"concept_id": pkg2.concept_id, "privacy": "public"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as up_exc:
            urllib.request.urlopen(up_req)
        assert up_exc.value.code == 400

        # 5. Headless Chrome UI render, animations, Instagram checkbox & Mode B UI (ZERO YouTube upload)
        from playwright.sync_api import sync_playwright

        _, exe = CONFIG.browser_executable()
        assert exe is not None
        screenshot_path = Path(
            r"C:\Users\khush\.gemini\antigravity\brain\1f0562b9-e59d-43eb-b8e1-7f305c52c941\dashboard_preview.png"
        )
        page_errors: list[str] = []
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=exe, headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 1520})
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.goto(base, wait_until="networkidle")
            page.wait_for_function("() => document.getElementById('kpiGenerated').textContent === '2'")

            # Verify Instagram checkbox column exists & reflects persisted state
            chk1 = page.locator(f"input.ig-checkbox[data-cid='{pkg1.concept_id}']")
            chk2 = page.locator(f"input.ig-checkbox[data-cid='{pkg2.concept_id}']")
            assert chk1.is_checked() is True
            assert chk2.is_checked() is False

            # Toggle pkg2 Instagram checkbox via UI click & verify persistence across page reload
            page.locator(f"label.ig-toggle:has(input[data-cid='{pkg2.concept_id}'])").click()
            page.wait_for_timeout(450)
            page.reload(wait_until="networkidle")
            assert page.locator(f"input.ig-checkbox[data-cid='{pkg2.concept_id}']").is_checked() is True

            # Verify mark_youtube_success NEVER wipes an existing Instagram tickmark
            store.mark_youtube_success(pkg2.concept_id, "YT_FAKE_202", "https://www.youtube.com/shorts/YT_FAKE_202", dry_run=False)
            page.reload(wait_until="networkidle")
            assert page.locator(f"input.ig-checkbox[data-cid='{pkg2.concept_id}']").is_checked() is True

            # Restore pkg2 failed/unchecked cleanly for final test assertions
            store.mark_youtube_failed(pkg2.concept_id, "Simulated quotaExceeded upload error")
            page.locator(f"label.ig-toggle:has(input[data-cid='{pkg2.concept_id}'])").click()
            page.wait_for_timeout(350)

            # Test Mode B switcher & planning in UI (strictly local plan, NO YouTube upload)
            page.click("#btnModeB")
            assert page.locator("#btnUploadYoutube").is_visible()
            page.fill("#cinIdeaInput", "Why deep ocean submarines stay cylindrical")
            page.select_option("#cinDurationSelect", "12")
            page.click("#btnCinPlan")
            page.wait_for_function("() => document.getElementById('kpiGenerated').textContent === '3'", timeout=15000)

            # Tick BOTH Mode B and pkg2 rapidly in sequence -> verify neither unticks!
            cin_ov = json.loads(urllib.request.urlopen(f"{base}/api/overview").read().decode("utf-8"))
            cin_items = [x for x in cin_ov["productions"] if x["production_mode"] == "cinematic_3d"]
            assert len(cin_items) == 1
            cin_cid = cin_items[0]["concept_id"]
            assert cin_items[0]["youtube_status"] == "pending"
            assert cin_items[0]["youtube_url"] == ""

            page.locator(f"label.ig-toggle:has(input[data-cid='{cin_cid}'])").click()
            page.locator(f"label.ig-toggle:has(input[data-cid='{pkg2.concept_id}'])").click()
            page.wait_for_timeout(700)
            assert page.locator(f"input.ig-checkbox[data-cid='{cin_cid}']").is_checked() is True
            assert page.locator(f"input.ig-checkbox[data-cid='{pkg2.concept_id}']").is_checked() is True
            page.reload(wait_until="networkidle")
            assert page.locator(f"input.ig-checkbox[data-cid='{cin_cid}']").is_checked() is True
            assert page.locator(f"input.ig-checkbox[data-cid='{pkg2.concept_id}']").is_checked() is True

            # Verify Mode B manual YouTube upload guard rejects unrendered Mode B cleanly (zero live upload)
            m_code, m_body = controller.upload_selected_to_youtube(cin_cid)
            assert m_code == 400
            assert "Cannot upload incomplete video" in m_body["error"]

            # Test Logs tab switching & Search filter cleanly
            page.click("button.tab-btn[data-tab='logs']")
            assert page.locator("#tabLogs").is_visible()
            page.click("button.tab-btn[data-tab='history']")
            assert page.locator("#tabHistory").is_visible()

            # Select pkg1 to display Mode A preview + capture full UI screenshot
            page.click(f"tr[data-cid='{pkg1.concept_id}']")
            page.wait_for_timeout(700)
            page.screenshot(path=str(screenshot_path), full_page=True)
            browser.close()

        assert not page_errors, f"Dashboard JS errors: {page_errors}"
        assert screenshot_path.exists()
    finally:
        server.shutdown()
        server.server_close()
