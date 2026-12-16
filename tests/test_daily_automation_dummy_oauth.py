"""End-to-end daily automation tests using dummy OAuth credentials & mocked YouTube API."""

import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httplib2
import pytest
from googleapiclient.errors import HttpError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.automation import run_daily_production, run_publish_queue
from studio.history import HistoryStore, get_ist_tz
from studio.logger import redact_secrets


class _DummyUploadRequest:
    def __init__(self, fail_once_503: bool, video_id: str) -> None:
        self._fail_once = fail_once_503
        self._video_id = video_id
        self._calls = 0

    def next_chunk(self):
        self._calls += 1
        if self._fail_once and self._calls == 1:
            resp = httplib2.Response({"status": 503})
            raise HttpError(resp, b"Temporary YouTube backend unavailable")
        return None, {"id": self._video_id}


class _DummyVideosResource:
    def __init__(self, fail_first_insert: bool = False, video_id: str = "DUMMY_YT_12345") -> None:
        self._fail_first = fail_first_insert
        self._video_id = video_id
        self.insert_calls: list[dict] = []

    def insert(self, part: str, body: dict, media_body):
        self.insert_calls.append({"part": part, "body": body})
        fail_now = self._fail_first and len(self.insert_calls) == 1
        return _DummyUploadRequest(fail_once_503=fail_now, video_id=self._video_id)


class DummyYouTubeService:
    def __init__(self, fail_first_insert: bool = False, video_id: str = "DUMMY_YT_12345") -> None:
        self._videos = _DummyVideosResource(fail_first_insert=fail_first_insert, video_id=video_id)

    def videos(self):
        return self._videos


def test_secret_redaction():
    raw = "Error token ya29.a0AfH6SMFakeToken client_secret=GOCSPX-DummySecret123 Bearer abc.def.ghi"
    masked = redact_secrets(raw)
    assert "ya29." not in masked
    assert "GOCSPX-" not in masked
    assert "abc.def.ghi" not in masked
    assert "[REDACTED]" in masked


def test_full_daily_automation_with_dummy_credentials(tmp_path: Path):
    db_path = tmp_path / "content_history.db"
    store = HistoryStore(db_path)
    out_root = tmp_path / "output"

    # Dummy OAuth credential files (never real secrets)
    cred_dir = tmp_path / "credentials"
    cred_dir.mkdir(parents=True, exist_ok=True)
    dummy_secrets = cred_dir / "youtube_client_secrets.json"
    dummy_token = cred_dir / "youtube_token.json"
    dummy_secrets.write_text(json.dumps({"installed": {"client_id": "dummy-client-id"}}), encoding="utf-8")
    dummy_token.write_text(json.dumps({"token": "dummy-token", "refresh_token": "dummy-refresh"}), encoding="utf-8")

    # 1. Pause/Resume switch check
    store.set_paused(True, reason="Maintenance test")
    paused_res = run_daily_production(store=store, output_root=out_root)
    assert paused_res["status"] == "paused"
    store.set_paused(False, reason="Resume test")

    # 2. Run complete daily production (09:00 IST simulation, scheduled for 14:30 IST)
    ist = get_ist_tz()
    sched_past = (datetime.now(ist) - timedelta(minutes=5)).isoformat()
    prod_res = run_daily_production(
        store=store,
        category="Business Stories",
        topic_hint="netflix-blockbuster-2000-offer",
        style="Tall Tale 3D",
        output_root=out_root,
        scheduled_publish_iso=sched_past,
    )
    assert prod_res["status"] == "queued"
    cid = prod_res["concept_id"]
    prod_dir = Path(prod_res["dated_folder"])
    assert prod_res["completeness"]["complete"] is True
    assert 25.0 <= prod_res["completeness"]["video"]["duration_s"] <= 30.0
    assert prod_res["completeness"]["video"]["width"] == 1080
    assert prod_res["completeness"]["video"]["height"] == 1920

    # Verify Instagram manual posting bundle ONLY (MP4 + ready-to-copy caption)
    ig_caption_path = Path(prod_res["instagram_caption_path"])
    assert ig_caption_path.exists()
    ig_txt = ig_caption_path.read_text(encoding="utf-8")
    assert "#" in ig_txt
    assert "follow" in ig_txt.lower() or "save" in ig_txt.lower()

    # 3. Verify dry-run mode on queue works safely without upload
    dry_res = run_publish_queue(
        store=store,
        confirm_publish=False,
        now_iso=datetime.now(ist).isoformat(),
        client_secrets_path=dummy_secrets,
        token_path=dummy_token,
    )
    assert dry_res["processed"][0]["status"] == "dry_run"

    # 4. Verify offline deferral when laptop is offline at publishing time
    offline_res = run_publish_queue(
        store=store,
        confirm_publish=True,
        now_iso=datetime.now(ist).isoformat(),
        online_check_fn=lambda: False,
        client_secrets_path=dummy_secrets,
        token_path=dummy_token,
    )
    assert offline_res["processed"][0]["status"] == "retry_wait"
    assert offline_res["processed"][0]["reason"] == "offline"

    # 5. Simulate temporary HTTP 503 failure -> retry_wait -> successful dummy upload
    dummy_yt = DummyYouTubeService(fail_first_insert=True, video_id="DUMMY_YT_98765")
    retry_res = run_publish_queue(
        store=store,
        confirm_publish=True,
        now_iso=(datetime.now(ist) + timedelta(minutes=1)).isoformat(),
        online_check_fn=lambda: True,
        youtube_service=dummy_yt,
        client_secrets_path=dummy_secrets,
        token_path=dummy_token,
    )
    assert retry_res["processed"][0]["status"] == "retry_wait"

    # Fast-forward past backoff window and retry upload
    future_iso = (datetime.now(ist) + timedelta(hours=1)).isoformat()
    live_res = run_publish_queue(
        store=store,
        confirm_publish=True,
        now_iso=future_iso,
        online_check_fn=lambda: True,
        youtube_service=dummy_yt,
        client_secrets_path=dummy_secrets,
        token_path=dummy_token,
    )
    assert live_res["processed"][0]["status"] == "uploaded"
    assert live_res["processed"][0]["video_id"] == "DUMMY_YT_98765"
    assert live_res["processed"][0]["youtube_url"] == "https://www.youtube.com/shorts/DUMMY_YT_98765"

    # Verify full YouTube Shorts metadata was sent in insert() payload
    sent_body = dummy_yt._videos.insert_calls[-1]["body"]
    assert "#Shorts" in sent_body["snippet"]["title"]
    assert "#" in sent_body["snippet"]["description"]
    assert len(sent_body["snippet"]["tags"]) >= 4
    assert sent_body["snippet"]["defaultLanguage"] == "en"
    assert sent_body["snippet"]["defaultAudioLanguage"] == "en-US"
    assert sent_body["status"]["embeddable"] is True

    # Verify SQLite saved publishing ID, URL, and logs
    q_item = store.get_queue_item(cid)
    assert q_item is not None
    assert q_item["youtube_status"] == "published"
    assert q_item["instagram_status"] == "manual_ready"
    assert q_item["youtube_video_id"] == "DUMMY_YT_98765"
    assert q_item["youtube_url"] == "https://www.youtube.com/shorts/DUMMY_YT_98765"

    # 6. Prevent duplicate re-enqueueing or duplicate upload
    with pytest.raises(RuntimeError, match="Duplicate upload blocked"):
        store.enqueue_video(
            concept_id=cid,
            topic_slug=q_item["topic_slug"],
            fingerprint=q_item["fingerprint"],
            idempotency_key=q_item["idempotency_key"],
            mp4_path=q_item["mp4_path"],
            dated_folder=q_item["dated_folder"],
            scheduled_for=sched_past,
        )

    # 7. Incomplete video guard: corrupt captions.ass on a new queued item -> blocked
    bad_dir = tmp_path / "bad_prod"
    bad_dir.mkdir(parents=True, exist_ok=True)
    (bad_dir / "concept_package.json").write_text(
        (prod_dir / "concept_package.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO publishing_queue (
                concept_id, topic_slug, fingerprint, idempotency_key, mp4_path,
                dated_folder, scheduled_for, youtube_status, instagram_status,
                attempts, max_attempts, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', 'manual_ready', 0, 5, ?, ?)
            """,
            (
                "incomplete-vid-001",
                "incomplete-slug",
                "fp-incomplete",
                "idem-incomplete",
                str(bad_dir / "final_short.mp4"),
                str(bad_dir),
                sched_past,
                sched_past,
                sched_past,
            ),
        )
    inc_res = run_publish_queue(
        store=store,
        confirm_publish=True,
        now_iso=future_iso,
        online_check_fn=lambda: True,
        youtube_service=dummy_yt,
    )
    assert inc_res["processed"][0]["status"] == "skipped_incomplete"
    assert len(store.list_logs(limit=30)) >= 4
