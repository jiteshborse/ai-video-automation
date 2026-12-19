"""Lightweight local web automation dashboard server (zero extra dependencies)."""

from __future__ import annotations

import json
import mimetypes
import re
import threading
import urllib.parse
from collections import defaultdict
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from studio.automation import _sha256_file, run_daily_production, run_publish_queue, today_ist_publish_iso
from studio.cinematic import (
    analyze_reference_channels,
    approve_cinematic_project,
    list_style_bibles,
    load_cinematic_project,
    plan_cinematic_project,
    render_cinematic_project,
    run_cinematic_qc,
)
from studio.config import CATEGORIES, CONFIG
from studio.history import HistoryStore, compute_fingerprint, get_ist_tz, now_ist_iso
from studio.logger import get_automation_logger, redact_secrets
from studio.models import MetadataBundle, validate_production_json
from studio.publishers.instagram import export_instagram_manual_bundle
from studio.publishers.youtube import (
    TransientUploadError,
    YouTubeReauthRequiredError,
    authorize_youtube_client,
    get_youtube_auth_status,
    is_online,
    publish_youtube_short,
)
from studio.video import render_video, verify_production_completeness

IST_TZ = get_ist_tz()
WEB_DASHBOARD_DIR = CONFIG.root_dir / "web_dashboard"
ALLOWED_MEDIA_FILES = {
    "thumbnail.jpg",
    "preview_thumbnail.jpg",
    "final_short_sheet.jpg",
    "preview_short_sheet.jpg",
    "final_short.mp4",
    "preview_short.mp4",
    "thumbnail_3d.jpg",
    "qc_sheet.jpg",
    "qc_sheet_preview.jpg",
    "final_3d.mp4",
    "preview_3d.mp4",
}


def _to_ist_date(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST_TZ)
        return dt.astimezone(IST_TZ).strftime("%Y-%m-%d")
    except Exception:
        return iso_str[:10]


def _to_ist_month(iso_str: str) -> str:
    d = _to_ist_date(iso_str)
    return d[:7] if len(d) >= 7 else ""


def _read_json_safe(path: Path) -> dict | list | None:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def _resolve_prod_dir(row: dict, output_dir: Path) -> Path | None:
    raw = row.get("output_dir") or ""
    if raw:
        p = Path(raw)
        if p.exists():
            return p
    cid = row["concept_id"]
    direct = output_dir / cid
    if direct.exists():
        return direct
    for sub in sorted(output_dir.glob("20??-??-??"), reverse=True):
        cand = sub / cid
        if cand.exists():
            return cand
    return None


def build_productions_list(store: HistoryStore, output_dir: Path | None = None) -> list[dict[str, Any]]:
    out_root = output_dir or CONFIG.output_dir
    history_rows = store.list_recent(limit=500)
    queue_by_cid = {q["concept_id"]: q for q in store.list_queue(limit=500)}

    items: list[dict[str, Any]] = []
    for row in history_rows:
        cid = row["concept_id"]
        q = queue_by_cid.get(cid, {})
        prod_dir = _resolve_prod_dir(row, out_root)
        mode = row.get("production_mode") or ("cinematic_3d" if prod_dir and (prod_dir / "cinematic_project.json").exists() else "ai_shorts")

        if mode == "cinematic_3d" and prod_dir and (prod_dir / "cinematic_project.json").exists():
            cin = _read_json_safe(prod_dir / "cinematic_project.json") or {}
            vo_timing = _read_json_safe(prod_dir / "vo_timing.json")
            qc_rep = _read_json_safe(prod_dir / "qc_report.json") or _read_json_safe(prod_dir / "qc_report_preview.json")
            duration_s = None
            if isinstance(vo_timing, dict) and vo_timing.get("duration_s"):
                duration_s = float(vo_timing["duration_s"])
            elif isinstance(cin, dict) and cin.get("target_duration_s"):
                duration_s = float(cin["target_duration_s"])

            has_thumb = (prod_dir / "thumbnail_3d.jpg").exists()
            has_sheet = (prod_dir / "qc_sheet.jpg").exists() or (prod_dir / "qc_sheet_preview.jpg").exists()
            sheet_name = "qc_sheet.jpg" if (prod_dir / "qc_sheet.jpg").exists() else ("qc_sheet_preview.jpg" if (prod_dir / "qc_sheet_preview.jpg").exists() else "")
            has_mp4 = (prod_dir / "final_3d.mp4").exists()
            has_preview = (prod_dir / "preview_3d.mp4").exists()

            pub_str = row.get("publishing_status") or ""
            ig_st = (
                "posted_manual"
                if (q.get("instagram_status") == "posted_manual" or "instagram:posted_manual" in pub_str)
                else (q.get("instagram_status") or ("manual_ready" if has_mp4 else "pending"))
            )
            ig_txt_path = prod_dir / "instagram_caption.txt"
            ig_caption = (
                ig_txt_path.read_text(encoding="utf-8").strip()
                if ig_txt_path.exists()
                else (cin.get("metadata") or {}).get("instagram_caption", "")
            )

            items.append(
                {
                    "concept_id": cid,
                    "production_mode": "cinematic_3d",
                    "reference_channel": cin.get("reference_channel") or row.get("reference_channel", ""),
                    "topic_slug": row.get("topic_slug", ""),
                    "concept_title": row.get("concept_title", ""),
                    "category": row.get("category", "Cinematic 3D"),
                    "visual_style": f"Cinematic 3D ({cin.get('archetype', '3D')})",
                    "script": row.get("script", ""),
                    "script_lines": [s.get("narration", "") for s in cin.get("scenes", [])],
                    "word_count": cin.get("word_count") or len((row.get("script") or "").split()),
                    "duration_s": round(duration_s, 2) if duration_s is not None else None,
                    "creation_date": row.get("creation_date", ""),
                    "creation_date_ist": _to_ist_date(row.get("creation_date", "")),
                    "production_status": row.get("production_status", cin.get("production_status", "planned")),
                    "publishing_status": pub_str or "unpublished",
                    "qc_status": row.get("qc_status", ""),
                    "approved_for_final": bool(cin.get("approved_for_final", False)),
                    "youtube_status": q.get("youtube_status") or (
                        "published" if "youtube:published" in pub_str else "pending"
                    ),
                    "instagram_status": ig_st,
                    "instagram_uploaded": ig_st == "posted_manual",
                    "scheduled_for": q.get("scheduled_for", ""),
                    "published_at": q.get("published_at", ""),
                    "youtube_video_id": q.get("youtube_video_id", ""),
                    "youtube_url": q.get("youtube_url", ""),
                    "last_error": redact_secrets(q.get("last_error", "")),
                    "attempts": q.get("attempts", 0),
                    "research_sources": cin.get("research_sources", []),
                    "metadata": cin.get("metadata", {}),
                    "storyboard": cin.get("scenes", []),
                    "characters": cin.get("characters", []),
                    "environments": cin.get("environments", []),
                    "qc_report": qc_rep or {},
                    "instagram_caption": ig_caption,
                    "dated_folder": str(prod_dir),
                    "thumbnail_url": f"/media/{cid}/thumbnail_3d.jpg" if has_thumb else (f"/media/{cid}/{sheet_name}" if has_sheet else ""),
                    "sheet_url": f"/media/{cid}/{sheet_name}" if has_sheet else "",
                    "video_url": f"/media/{cid}/final_3d.mp4" if has_mp4 else "",
                    "preview_url": f"/media/{cid}/preview_3d.mp4" if has_preview else "",
                }
            )
            continue

        pkg = _read_json_safe(prod_dir / "concept_package.json") if prod_dir else None
        report = _read_json_safe(prod_dir / "production_report.json") if prod_dir else None
        vo_timing = _read_json_safe(prod_dir / "vo_timing.json") if prod_dir else None
        sources = _read_json_safe(prod_dir / "research.json") if prod_dir else None

        duration_s = None
        if isinstance(report, dict) and report.get("duration_s"):
            duration_s = float(report["duration_s"])
        elif isinstance(vo_timing, dict) and vo_timing.get("duration_s"):
            duration_s = float(vo_timing["duration_s"])
        elif isinstance(pkg, dict) and pkg.get("target_duration_s"):
            duration_s = float(pkg["target_duration_s"])

        visual_style = (
            (report.get("visual_style") if isinstance(report, dict) else None)
            or (pkg.get("visual_style") if isinstance(pkg, dict) else None)
            or "Tall Tale 3D"
        )

        # Resolve media availability
        has_thumb = bool(prod_dir and (prod_dir / "thumbnail.jpg").exists())
        has_sheet = bool(prod_dir and (prod_dir / "final_short_sheet.jpg").exists())
        has_mp4 = bool(prod_dir and (prod_dir / "final_short.mp4").exists())
        has_preview = bool(prod_dir and (prod_dir / "preview_short.mp4").exists())
        ig_txt_path = prod_dir / "instagram_caption.txt" if prod_dir else None
        ig_caption = ""
        if ig_txt_path and ig_txt_path.exists():
            ig_caption = ig_txt_path.read_text(encoding="utf-8").strip()
        elif isinstance(pkg, dict):
            ig_caption = (pkg.get("metadata") or {}).get("instagram_caption", "")

        pub_str = row.get("publishing_status") or ""
        yt_status = q.get("youtube_status") or (
            "published" if "youtube:published" in pub_str
            else "dry_run_ready" if "dry_run" in pub_str
            else "pending"
        )
        ig_status = (
            "posted_manual"
            if (q.get("instagram_status") == "posted_manual" or "instagram:posted_manual" in pub_str)
            else (
                q.get("instagram_status")
                or ("manual_ready" if ("instagram:manual_ready" in pub_str or ig_caption or has_mp4) else "pending")
            )
        )

        parsed_sources = []
        try:
            parsed_sources = json.loads(row.get("research_sources") or "[]")
        except Exception:
            parsed_sources = []
        if not parsed_sources and isinstance(sources, dict):
            parsed_sources = sources.get("sources", [])

        items.append(
            {
                "concept_id": cid,
                "production_mode": "ai_shorts",
                "reference_channel": "",
                "topic_slug": row.get("topic_slug", ""),
                "concept_title": row.get("concept_title", ""),
                "category": row.get("category", ""),
                "visual_style": visual_style,
                "script": row.get("script", ""),
                "script_lines": pkg.get("script_lines", []) if isinstance(pkg, dict) else [],
                "word_count": pkg.get("word_count") if isinstance(pkg, dict) else len((row.get("script") or "").split()),
                "duration_s": round(duration_s, 2) if duration_s is not None else None,
                "creation_date": row.get("creation_date", ""),
                "creation_date_ist": _to_ist_date(row.get("creation_date", "")),
                "production_status": row.get("production_status", "script_ready"),
                "publishing_status": row.get("publishing_status", "unpublished"),
                "youtube_status": yt_status,
                "instagram_status": ig_status,
                "instagram_uploaded": ig_status == "posted_manual",
                "scheduled_for": q.get("scheduled_for", ""),
                "published_at": q.get("published_at", ""),
                "youtube_video_id": q.get("youtube_video_id", ""),
                "youtube_url": q.get("youtube_url", ""),
                "last_error": redact_secrets(q.get("last_error", "")),
                "attempts": q.get("attempts", 0),
                "research_sources": parsed_sources,
                "metadata": pkg.get("metadata", {}) if isinstance(pkg, dict) else {},
                "storyboard": pkg.get("storyboard", []) if isinstance(pkg, dict) else [],
                "instagram_caption": ig_caption,
                "dated_folder": str(prod_dir) if prod_dir else "",
                "thumbnail_url": f"/media/{cid}/thumbnail.jpg" if has_thumb else (f"/media/{cid}/final_short_sheet.jpg" if has_sheet else ""),
                "sheet_url": f"/media/{cid}/final_short_sheet.jpg" if has_sheet else "",
                "video_url": f"/media/{cid}/final_short.mp4" if has_mp4 else "",
                "preview_url": f"/media/{cid}/preview_short.mp4" if has_preview else "",
            }
        )
    return items


def build_overview(store: HistoryStore, output_dir: Path | None = None, job_state: dict | None = None) -> dict[str, Any]:
    productions = build_productions_list(store, output_dir)
    today_ist = datetime.now(IST_TZ).strftime("%Y-%m-%d")
    this_month_ist = today_ist[:7]

    total_generated = len(productions)
    successfully_published = sum(1 for p in productions if p["youtube_status"] == "published")
    failed_uploads = sum(
        1 for p in productions if p["youtube_status"] in ("failed", "reauth_required", "skipped_incomplete", "duplicate_blocked")
    )
    pending_approval = sum(
        1
        for p in productions
        if p["youtube_status"] in ("queued", "dry_run_ready", "retry_wait", "pending")
    )

    # Today's pipeline status
    todays_items = [p for p in productions if p["creation_date_ist"] == today_ist]
    latest_today = todays_items[0] if todays_items else (productions[0] if productions else None)

    paused, pause_reason = store.is_paused()

    if todays_items:
        t_prod = todays_items[0]
        today_video_label = (
            "Rendered"
            if t_prod["production_status"] in ("rendered", "validated_ready", "qc_passed", "final_rendered")
            else "Preview Ready"
            if t_prod["production_status"] in ("preview_ready", "preview_rendered", "preview_qc_passed")
            else "Script Ready"
        )
        yt_map = {
            "published": "Published",
            "queued": "Scheduled",
            "retry_wait": "Retry Wait",
            "dry_run_ready": "Dry-Run Ready",
            "manual_ready": "Manual Upload",
            "reauth_required": "Re-auth YouTube",
            "failed": "Failed",
            "skipped_incomplete": "Incomplete",
        }
        today_yt_label = yt_map.get(t_prod["youtube_status"], "Manual Only" if paused else "Pending")
        today_ig_label = "Uploaded" if t_prod["instagram_status"] == "posted_manual" else (
            "Ready to Copy" if t_prod["instagram_status"] == "manual_ready" else "Pending"
        )
    else:
        today_video_label = "Manual Mode" if paused else "Not Run Yet"
        today_yt_label = "Manual Only" if paused else "Scheduled 14:30"
        today_ig_label = "Pending"

    # Daily & Monthly Stats
    daily_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"generated": 0, "published": 0, "failed": 0})
    monthly_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"generated": 0, "published": 0, "failed": 0})
    category_counts: dict[str, int] = {cat: 0 for cat in CATEGORIES}

    for p in productions:
        d = p["creation_date_ist"]
        m = _to_ist_month(p["creation_date"])
        if d:
            daily_counts[d]["generated"] += 1
            if p["youtube_status"] == "published":
                daily_counts[d]["published"] += 1
            elif p["youtube_status"] in ("failed", "skipped_incomplete"):
                daily_counts[d]["failed"] += 1
        if m:
            monthly_counts[m]["generated"] += 1
            if p["youtube_status"] == "published":
                monthly_counts[m]["published"] += 1
            elif p["youtube_status"] in ("failed", "skipped_incomplete"):
                monthly_counts[m]["failed"] += 1
        cat = p["category"]
        if cat in category_counts:
            category_counts[cat] += 1

    daily_series = [
        {"date": k, **daily_counts[k]} for k in sorted(daily_counts.keys())[-14:]
    ]
    monthly_series = [
        {"month": k, **monthly_counts[k]} for k in sorted(monthly_counts.keys())[-6:]
    ]

    logs = store.list_logs(limit=40)

    # Also read recent lines from automation.log if present
    file_log_tail: list[str] = []
    log_file = CONFIG.logs_dir / "automation.log"
    if log_file.exists():
        lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
        file_log_tail = [redact_secrets(ln) for ln in lines[-30:]]

    return {
        "now_ist": now_ist_iso(),
        "today_ist": today_ist,
        "this_month_ist": this_month_ist,
        "schedule": {
            "timezone": CONFIG.timezone_name,
            "produce_time": CONFIG.daily_produce_hhmm,
            "publish_time": CONFIG.daily_publish_hhmm,
        },
        "automation": {
            "paused": paused,
            "pause_reason": pause_reason,
            "active_job": job_state or {"running": False},
        },
        "youtube_auth": get_youtube_auth_status(),
        "kpis": {
            "videos_generated": total_generated,
            "successfully_published": successfully_published,
            "pending_approval": pending_approval,
            "failed_uploads": failed_uploads,
            "generated_today": daily_counts[today_ist]["generated"],
            "generated_this_month": monthly_counts[this_month_ist]["generated"],
            "published_this_month": monthly_counts[this_month_ist]["published"],
        },
        "today_pipeline": {
            "todays_video": today_video_label,
            "youtube_upload": today_yt_label,
            "instagram_reel": today_ig_label,
            "latest_concept_id": latest_today["concept_id"] if latest_today else None,
        },
        "stats": {
            "daily": daily_series,
            "monthly": monthly_series,
            "by_category": category_counts,
        },
        "productions": productions,
        "cinematic_styles": [
            {
                "channel_name": b.get("channel_name", ""),
                "channel_slug": b.get("channel_slug", ""),
                "archetype": b.get("archetype", ""),
                "character_style": b.get("character_style", ""),
                "lighting_mood": b.get("lighting_mood", ""),
            }
            for b in list_style_bibles()
        ],
        "logs": logs,
        "file_log_tail": file_log_tail,
    }


class DashboardController:
    """Thread-safe controller managing SQLite store and background render/publish jobs."""

    def __init__(self, db_path: Path | None = None, output_dir: Path | None = None) -> None:
        self.store = HistoryStore(db_path)
        self.output_dir = output_dir or CONFIG.output_dir
        self._lock = threading.Lock()
        self._job_state: dict[str, Any] = {
            "running": False,
            "type": "",
            "message": "",
            "started_at": "",
            "finished_at": "",
            "last_error": "",
            "last_concept_id": "",
        }

    def overview(self) -> dict[str, Any]:
        with self._lock:
            job_copy = dict(self._job_state)
        return build_overview(self.store, self.output_dir, job_copy)

    def start_background_generation(
        self,
        preview: bool = False,
        category: str | None = None,
        style: str | None = None,
        topic_hint: str | None = None,
    ) -> tuple[bool, dict]:
        with self._lock:
            if self._job_state["running"]:
                return False, {"error": f"Job already running: {self._job_state['type']}"}
            self._job_state = {
                "running": True,
                "type": "preview" if preview else "generate_and_render",
                "message": "Researching concept, generating voiceover, and rendering MP4...",
                "started_at": now_ist_iso(),
                "finished_at": "",
                "last_error": "",
                "last_concept_id": "",
            }

        def _worker() -> None:
            log = get_automation_logger()
            try:
                if preview:
                    from studio.audio import mix_audio_track
                    from studio.captions import save_caption_artifacts
                    from studio.creative import generate_daily_concept, save_dated_production
                    from studio.voiceover import generate_voiceover

                    pkg = generate_daily_concept(
                        history=self.store,
                        category=category or None,
                        topic_hint=topic_hint or None,
                        style=style or None,
                        output_root=self.output_dir,
                        record=True,
                        save_files=True,
                    )
                    prod_dir = Path(pkg.dated_folder)
                    timing = generate_voiceover(pkg, prod_dir)
                    save_dated_production(pkg)
                    chunks_path, _ = save_caption_artifacts(timing, prod_dir)
                    mixed = mix_audio_track(
                        prod_dir / "vo.wav",
                        pkg.storyboard,
                        pkg.music_mood,
                        float(timing["duration_s"]),
                        prod_dir / "mixed_audio.m4a",
                        timing_payload=timing,
                    )
                    render_video(pkg, timing, chunks_path, mixed, prod_dir / "preview_short.mp4", preview=True)
                    self.store.update_status(pkg.concept_id, production_status="preview_ready", output_dir=str(prod_dir))
                    cid = pkg.concept_id
                    msg = f"Preview ready for {cid}"
                else:
                    res = run_daily_production(
                        store=self.store,
                        category=category or None,
                        topic_hint=topic_hint or None,
                        style=style or None,
                        output_root=self.output_dir,
                        ignore_pause=True,
                        auto_queue_youtube=False,
                    )
                    cid = res.get("concept_id", "")
                    msg = f"Rendered & ready for manual YouTube upload: {cid}" if cid else str(res)

                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": msg,
                            "finished_at": now_ist_iso(),
                            "last_concept_id": cid,
                        }
                    )
            except Exception as exc:
                log.exception("Dashboard background job failed: %s", exc)
                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": "Job failed",
                            "finished_at": now_ist_iso(),
                            "last_error": redact_secrets(str(exc)),
                        }
                    )

        threading.Thread(target=_worker, daemon=True).start()
        return True, {"status": "started", "job": self._job_state}

    def start_background_render_selected(
        self,
        concept_id: str,
        style: str | None = None,
    ) -> tuple[bool, dict]:
        with self._lock:
            if self._job_state["running"]:
                return False, {"error": f"Job already running: {self._job_state['type']}"}
            self._job_state = {
                "running": True,
                "type": "render_selected",
                "message": f"Rendering 1080x1920 MP4 for {concept_id}...",
                "started_at": now_ist_iso(),
                "finished_at": "",
                "last_error": "",
                "last_concept_id": concept_id,
            }

        def _worker() -> None:
            log = get_automation_logger()
            try:
                from studio.audio import mix_audio_track
                from studio.captions import save_caption_artifacts
                from studio.creative import save_dated_production
                from studio.voiceover import generate_voiceover

                prods = {p["concept_id"]: p for p in build_productions_list(self.store, self.output_dir)}
                prod = prods.get(concept_id)
                if not prod or not prod["dated_folder"]:
                    raise FileNotFoundError(f"Production folder not found for {concept_id}")
                prod_dir = Path(prod["dated_folder"])
                pkg = validate_production_json(prod_dir / "concept_package.json")
                if style:
                    pkg.visual_style = style  # type: ignore[assignment]

                timing = generate_voiceover(pkg, prod_dir, voice=pkg.voice, speed=pkg.speed)
                save_dated_production(pkg)
                chunks_path, _ = save_caption_artifacts(timing, prod_dir)
                mixed = mix_audio_track(
                    prod_dir / "vo.wav",
                    pkg.storyboard,
                    pkg.music_mood,
                    float(timing["duration_s"]),
                    prod_dir / "mixed_audio.m4a",
                    timing_payload=timing,
                )
                out_mp4 = prod_dir / "final_short.mp4"
                render_video(
                    pkg,
                    timing,
                    chunks_path,
                    mixed,
                    out_mp4,
                    make_sheet=True,
                    preview=False,
                    style_override=style or None,
                )
                verify_production_completeness(prod_dir, preview=False)
                ig_bundle = export_instagram_manual_bundle(out_mp4, pkg.metadata, prod_dir)
                mp4_hash = _sha256_file(out_mp4)
                idem = f"{pkg.concept_id}:{mp4_hash}"
                self.store.enqueue_video(
                    concept_id=pkg.concept_id,
                    topic_slug=pkg.topic_slug,
                    fingerprint=pkg.fingerprint,
                    idempotency_key=idem,
                    mp4_path=str(out_mp4),
                    dated_folder=str(prod_dir),
                    scheduled_for=today_ist_publish_iso(),
                    instagram_caption_path=ig_bundle["caption_path"],
                    initial_youtube_status="manual_ready",
                )
                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": f"Rendered and validated {concept_id}",
                            "finished_at": now_ist_iso(),
                            "last_concept_id": concept_id,
                        }
                    )
            except Exception as exc:
                log.exception("Dashboard render-selected failed: %s", exc)
                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": "Render failed",
                            "finished_at": now_ist_iso(),
                            "last_error": redact_secrets(str(exc)),
                        }
                    )

        threading.Thread(target=_worker, daemon=True).start()
        return True, {"status": "started", "job": self._job_state}

    @staticmethod
    def _cinematic_metadata_bundle(proj: Any) -> MetadataBundle:
        md = proj.metadata or {}
        tags = list(md.get("youtube_tags") or [])
        if len(tags) < 3:
            tags = list(dict.fromkeys([*tags, "shorts", "3danimation", "storytelling"]))
        hashtags = list(md.get("hashtags") or [])
        if len(hashtags) < 4:
            hashtags = list(dict.fromkeys([*hashtags, "#shorts", "#3d", "#reels", "#animation"]))
        title = str(md.get("youtube_title") or f"{proj.title} #Shorts")[:100]
        if len(title) < 5:
            title = f"{title} Short"
        desc = str(md.get("youtube_description") or f"{proj.idea}\n\n" + " ".join(hashtags))
        if len(desc) < 20:
            desc = f"{desc} — Cinematic 3D Short created in AI Shorts Studio."
        ig_cap = str(md.get("instagram_caption") or f"{proj.idea}\n\n" + " ".join(hashtags))[:2200]
        if len(ig_cap) < 20:
            ig_cap = f"{ig_cap}\n\nFollow for more 3D animated stories!"
        return MetadataBundle(
            youtube_title=title,
            youtube_description=desc,
            youtube_tags=tags,
            instagram_caption=ig_cap,
            hashtags=hashtags,
        )

    def upload_selected_to_youtube(
        self,
        concept_id: str,
        privacy: str = "public",
        youtube_service: Any | None = None,
        client_secrets_path: Path | None = None,
        token_path: Path | None = None,
    ) -> tuple[int, dict]:
        """Manually upload the selected rendered Mode A or Mode B video to YouTube."""
        log = get_automation_logger()
        prods = {p["concept_id"]: p for p in build_productions_list(self.store, self.output_dir)}
        prod = prods.get(concept_id)
        if not prod or not prod["dated_folder"]:
            return 404, {"error": f"Production not found: {concept_id}"}

        prod_dir = Path(prod["dated_folder"])
        is_cin = prod.get("production_mode") == "cinematic_3d" or (prod_dir / "cinematic_project.json").exists()
        out_mp4 = prod_dir / ("final_3d.mp4" if is_cin else "final_short.mp4")
        mp4_hash = _sha256_file(out_mp4) if out_mp4.exists() else "missing"
        idem = f"{concept_id}:{mp4_hash}"
        is_dup, dup_reason = self.store.has_published_duplicate(
            concept_id, prod.get("topic_slug", ""), "", idem
        )
        if is_dup:
            return 409, {"error": f"Duplicate upload blocked: {dup_reason}"}

        try:
            if is_cin:
                proj = load_cinematic_project(prod_dir)
                if not out_mp4.exists():
                    raise FileNotFoundError(f"Final 3D video not rendered yet: {out_mp4}")
                qc = run_cinematic_qc(prod_dir, preview=False)
                if not qc.get("passed"):
                    raise RuntimeError("Cinematic 3D QC failed: " + "; ".join(qc.get("issues", ["unknown"])))
                metadata_bundle = self._cinematic_metadata_bundle(proj)
                upload_cid = proj.project_id
                upload_slug = proj.project_id
                upload_fp = compute_fingerprint(proj.project_id, " ".join(s.narration for s in proj.scenes))
                upload_cat = "Cinematic 3D"
            else:
                verify_production_completeness(prod_dir, preview=False)
                pkg = validate_production_json(prod_dir / "concept_package.json")
                metadata_bundle = pkg.metadata
                upload_cid = pkg.concept_id
                upload_slug = pkg.topic_slug
                upload_fp = pkg.fingerprint
                upload_cat = pkg.category
        except Exception as exc:
            msg = f"Cannot upload incomplete video {concept_id}: {exc}"
            log.error(msg)
            return 400, {"error": msg}

        is_dup2, dup_reason2 = self.store.has_published_duplicate(
            upload_cid, upload_slug, upload_fp, idem
        )
        if is_dup2:
            return 409, {"error": f"Duplicate upload blocked: {dup_reason2}"}

        if not self.store.get_queue_item(upload_cid):
            ig_bundle = export_instagram_manual_bundle(out_mp4, metadata_bundle, prod_dir)
            self.store.enqueue_video(
                concept_id=upload_cid,
                topic_slug=upload_slug,
                fingerprint=upload_fp,
                idempotency_key=idem,
                mp4_path=str(out_mp4),
                dated_folder=str(prod_dir),
                scheduled_for=now_ist_iso(),
                instagram_caption_path=ig_bundle["caption_path"],
                initial_youtube_status="manual_ready",
            )

        if youtube_service is None and not is_online():
            msg = "Laptop is offline. Video remains ready for manual retry when online."
            self.store.mark_youtube_retry(upload_cid, msg, next_retry_at=now_ist_iso(), event_type="offline_defer")
            return 503, {"status": "retry_wait", "error": msg}

        try:
            res = publish_youtube_short(
                mp4_path=out_mp4,
                metadata=metadata_bundle,
                out_dir=prod_dir,
                privacy_status=privacy,
                confirm_publish=True,
                verify_complete=False,
                category=upload_cat,
                youtube_service=youtube_service,
                client_secrets_path=client_secrets_path,
                token_path=token_path,
            )
            self.store.mark_youtube_success(
                concept_id=upload_cid,
                video_id=res.get("video_id", ""),
                url=res.get("youtube_url", ""),
                dry_run=False,
            )
            log.info("Manual dashboard YouTube upload complete: %s -> %s", upload_cid, res.get("youtube_url", ""))
            return 200, {"concept_id": upload_cid, **res}
        except YouTubeReauthRequiredError as exc:
            msg = redact_secrets(str(exc))
            self.store.mark_youtube_failed(upload_cid, msg, status="reauth_required")
            return 401, {"status": "reauth_required", "reauth_required": True, "error": msg}
        except TransientUploadError as exc:
            msg = redact_secrets(str(exc))
            self.store.mark_youtube_retry(upload_cid, msg, next_retry_at=now_ist_iso())
            return 503, {"status": "retry_wait", "error": msg}
        except Exception as exc:
            msg = redact_secrets(str(exc))
            self.store.mark_youtube_failed(upload_cid, msg)
            return 500, {"status": "failed", "error": msg}

    def start_background_reauth_youtube(self) -> tuple[bool, dict]:
        with self._lock:
            if self._job_state["running"]:
                return False, {"error": f"Job already running: {self._job_state['type']}"}
            self._job_state = {
                "running": True,
                "type": "youtube_reauth",
                "message": "Complete Google OAuth consent in the browser window that opens...",
                "started_at": now_ist_iso(),
                "finished_at": "",
                "last_error": "",
                "last_concept_id": "",
            }

        def _worker() -> None:
            log = get_automation_logger()
            try:
                authorize_youtube_client(interactive=True)
                self.store.log_event("system", "youtube", "reauth_success", "YouTube OAuth token re-authorized cleanly")
                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": "YouTube OAuth token refreshed! You can upload selected shorts now.",
                            "finished_at": now_ist_iso(),
                        }
                    )
            except Exception as exc:
                msg = redact_secrets(str(exc))
                log.exception("Dashboard YouTube re-auth failed: %s", exc)
                self.store.log_event("system", "youtube", "reauth_error", msg)
                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": "YouTube re-auth failed",
                            "finished_at": now_ist_iso(),
                            "last_error": msg,
                        }
                    )

        threading.Thread(target=_worker, daemon=True).start()
        return True, {"status": "started", "job": self._job_state}

    def mark_instagram_posted(self, concept_id: str, posted: bool = True) -> dict:
        new_ig = "posted_manual" if posted else "manual_ready"
        now = now_ist_iso()
        with self.store._connect() as conn:
            conn.execute(
                "UPDATE publishing_queue SET instagram_status = ?, updated_at = ? WHERE concept_id = ?",
                (new_ig, now, concept_id),
            )
            q_row = conn.execute("SELECT youtube_status FROM publishing_queue WHERE concept_id = ?", (concept_id,)).fetchone()
            h_row = conn.execute("SELECT publishing_status FROM content_history WHERE concept_id = ?", (concept_id,)).fetchone()

            yt_st = q_row["youtube_status"] if q_row else "pending"
            if not q_row and h_row and h_row["publishing_status"]:
                m = re.search(r"youtube:([A-Za-z0-9_]+)", h_row["publishing_status"])
                if m:
                    yt_st = m.group(1)

            conn.execute(
                "UPDATE content_history SET publishing_status = ? WHERE concept_id = ?",
                (f"youtube:{yt_st} | instagram:{new_ig}", concept_id),
            )
        self.store.log_event(
            concept_id,
            "instagram",
            new_ig,
            "Marked as uploaded on Instagram" if posted else "Unmarked Instagram upload status",
        )
        return {
            "status": "ok",
            "concept_id": concept_id,
            "instagram_status": new_ig,
            "instagram_uploaded": posted,
        }

    # --- Mode B: Cinematic 3D Controller Methods ---
    def plan_cinematic(
        self,
        idea: str,
        reference_channel: str = "Zelva",
        target_duration_s: float = 14.0,
        voice: str | None = None,
    ) -> dict[str, Any]:
        cin_out_root = (
            self.output_dir / "cinematic"
            if self.output_dir != CONFIG.output_dir
            else CONFIG.cinematic_output_dir
        )
        proj = plan_cinematic_project(
            idea=idea,
            reference_channel=reference_channel,
            target_duration_s=float(target_duration_s),
            voice=voice,
            output_root=cin_out_root,
        )
        self.store.record_production(
            concept_id=proj.project_id,
            topic_slug=proj.project_id,
            concept_title=proj.title,
            category=f"Cinematic 3D ({proj.reference_channel})",
            research_sources=proj.research_sources,
            script=" ".join(s.narration for s in proj.scenes),
            creation_date=proj.creation_date,
            production_status="planned",
            publishing_status="unpublished",
            output_dir=proj.project_dir,
            production_mode="cinematic_3d",
            reference_channel=proj.reference_channel,
        )
        self.store.log_event(proj.project_id, "cinematic", "planned", f"Planned 3D scenes ({proj.reference_channel})")
        return proj.model_dump()

    def approve_cinematic(self, project_id: str, approved: bool = True) -> tuple[int, dict]:
        prods = {p["concept_id"]: p for p in build_productions_list(self.store, self.output_dir)}
        prod = prods.get(project_id)
        if not prod or not prod["dated_folder"]:
            return 404, {"error": f"Cinematic project not found: {project_id}"}
        proj = approve_cinematic_project(prod["dated_folder"], approved=approved)
        self.store.update_status(project_id, production_status=proj.production_status)
        self.store.log_event(project_id, "cinematic", "approved" if approved else "rejected", f"Approved={approved}")
        return 200, {"status": proj.production_status, "project_id": project_id, "approved_for_final": proj.approved_for_final}

    def start_cinematic_render(
        self,
        project_id: str,
        preview: bool = False,
        allow_unapproved: bool = True,
    ) -> tuple[bool, dict]:
        with self._lock:
            if self._job_state["running"]:
                return False, {"error": f"Job already running: {self._job_state['type']}"}
            self._job_state = {
                "running": True,
                "type": "cinematic_preview" if preview else "cinematic_final",
                "message": f"Rendering Cinematic 3D {'preview' if preview else 'final 1080x1920'} for {project_id}...",
                "started_at": now_ist_iso(),
                "finished_at": "",
                "last_error": "",
                "last_concept_id": project_id,
            }

        def _worker() -> None:
            log = get_automation_logger()
            try:
                prods = {p["concept_id"]: p for p in build_productions_list(self.store, self.output_dir)}
                prod = prods.get(project_id)
                if not prod or not prod["dated_folder"]:
                    raise FileNotFoundError(f"Cinematic project folder not found for {project_id}")
                pdir = Path(prod["dated_folder"])
                if not preview and allow_unapproved:
                    proj = load_cinematic_project(pdir)
                    if not proj.approved_for_final:
                        approve_cinematic_project(pdir, True)
                res = render_cinematic_project(pdir, preview=preview, allow_unapproved_final=allow_unapproved)
                qc = run_cinematic_qc(pdir, preview=preview)
                if not preview and (pdir / "final_3d.mp4").exists():
                    proj = load_cinematic_project(pdir)
                    export_instagram_manual_bundle(
                        pdir / "final_3d.mp4",
                        self._cinematic_metadata_bundle(proj),
                        pdir,
                    )
                status = (
                    ("preview_qc_passed" if qc["passed"] else "preview_qc_failed")
                    if preview
                    else ("qc_passed" if qc["passed"] else "qc_failed")
                )
                self.store.update_status(
                    project_id,
                    production_status=status,
                    qc_status="passed" if qc["passed"] else "failed",
                    output_dir=str(pdir),
                )
                self.store.log_event(
                    project_id,
                    "cinematic",
                    status,
                    f"Cinematic {'preview' if preview else 'final'} render finished (qc_passed={qc['passed']})",
                )
                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": f"Cinematic 3D {'preview' if preview else 'final'} complete ({res.get('duration_s')}s, QC={'PASS' if qc['passed'] else 'FAIL'})",
                            "finished_at": now_ist_iso(),
                            "last_concept_id": project_id,
                        }
                    )
            except Exception as exc:
                log.exception("Dashboard cinematic render failed: %s", exc)
                with self._lock:
                    self._job_state.update(
                        {
                            "running": False,
                            "message": "Cinematic render failed",
                            "finished_at": now_ist_iso(),
                            "last_error": redact_secrets(str(exc)),
                        }
                    )

        threading.Thread(target=_worker, daemon=True).start()
        return True, {"status": "started", "job": self._job_state}


def make_handler(controller: DashboardController):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep console clean

        def _send_json(self, data: Any, status: int = 200) -> None:
            raw = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 1_000_000))
            return json.loads(raw.decode("utf-8")) if raw else {}

        def _serve_static(self, rel_path: str) -> None:
            clean = rel_path.lstrip("/") or "index.html"
            target = (WEB_DASHBOARD_DIR / clean).resolve()
            if not str(target).startswith(str(WEB_DASHBOARD_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _serve_media(self, concept_id: str, filename: str) -> None:
            if filename not in ALLOWED_MEDIA_FILES or not re.match(r"^[A-Za-z0-9\-_]+$", concept_id):
                self.send_error(HTTPStatus.FORBIDDEN, "Invalid media request")
                return
            prods = {p["concept_id"]: p for p in build_productions_list(controller.store, controller.output_dir)}
            prod = prods.get(concept_id)
            if not prod or not prod["dated_folder"]:
                self.send_error(HTTPStatus.NOT_FOUND, "Production not found")
                return
            target = (Path(prod["dated_folder"]) / filename).resolve()
            if not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Media file not found")
                return

            size = target.stat().st_size
            mime, _ = mimetypes.guess_type(str(target))
            range_hdr = self.headers.get("Range")
            if range_hdr and range_hdr.startswith("bytes="):
                spec = range_hdr.split("=", 1)[1].split(",")[0]
                start_s, _, end_s = spec.partition("-")
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else size - 1
                end = min(end, size - 1)
                if start > end or start >= size:
                    self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    return
                chunk_len = end - start + 1
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Type", mime or "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(chunk_len))
                self.end_headers()
                with target.open("rb") as fh:
                    fh.seek(start)
                    self.wfile.write(fh.read(chunk_len))
                return

            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with target.open("rb") as fh:
                while buf := fh.read(65536):
                    self.wfile.write(buf)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path == "/healthz":
                self._send_json({"status": "ok"})
            elif path == "/api/overview":
                self._send_json(controller.overview())
            elif path.startswith("/media/"):
                parts = path.strip("/").split("/")
                if len(parts) == 3:
                    self._serve_media(parts[1], parts[2])
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
            else:
                self._serve_static("index.html" if path == "/" else path)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json_body()
                if path == "/api/actions/pause":
                    controller.store.set_paused(True, reason=str(body.get("reason", "Paused from dashboard")))
                    self._send_json({"status": "paused"})
                elif path == "/api/actions/resume":
                    controller.store.set_paused(False, reason="Resumed from dashboard")
                    self._send_json({"status": "resumed"})
                elif path == "/api/actions/generate":
                    ok, payload = controller.start_background_generation(
                        preview=bool(body.get("preview", False)),
                        category=body.get("category") or None,
                        style=body.get("style") or None,
                        topic_hint=body.get("topic_hint") or None,
                    )
                    self._send_json(payload, status=200 if ok else 409)
                elif path == "/api/actions/render-selected":
                    cid = str(body.get("concept_id", ""))
                    if not cid:
                        self._send_json({"error": "concept_id required"}, status=400)
                        return
                    ok, payload = controller.start_background_render_selected(
                        concept_id=cid,
                        style=body.get("style") or None,
                    )
                    self._send_json(payload, status=200 if ok else 409)
                elif path == "/api/actions/upload-selected":
                    cid = str(body.get("concept_id", ""))
                    if not cid:
                        self._send_json({"error": "concept_id required"}, status=400)
                        return
                    code, payload = controller.upload_selected_to_youtube(
                        concept_id=cid,
                        privacy=str(body.get("privacy", "public")),
                    )
                    self._send_json(payload, status=code)
                elif path == "/api/actions/auth-youtube":
                    ok, payload = controller.start_background_reauth_youtube()
                    self._send_json(payload, status=200 if ok else 409)
                elif path == "/api/actions/publish-now":
                    confirm = bool(body.get("confirm_publish", False))
                    res = run_publish_queue(
                        store=controller.store,
                        confirm_publish=confirm,
                        privacy_status=body.get("privacy", "public"),
                        now_iso=now_ist_iso(),
                    )
                    self._send_json(res)
                elif path == "/api/actions/mark-ig-posted":
                    cid = str(body.get("concept_id", ""))
                    if not cid:
                        self._send_json({"error": "concept_id required"}, status=400)
                        return
                    posted_flag = bool(body.get("posted", True))
                    self._send_json(controller.mark_instagram_posted(cid, posted=posted_flag))
                elif path == "/api/cinematic/analyze-refs":
                    summary = analyze_reference_channels(frames_per_clip=int(body.get("frames", 4)))
                    self._send_json({"status": "ok", "channels": summary})
                elif path == "/api/cinematic/plan":
                    idea = str(body.get("idea", "")).strip()
                    if not idea:
                        self._send_json({"error": "idea is required"}, status=400)
                        return
                    proj = controller.plan_cinematic(
                        idea=idea,
                        reference_channel=str(body.get("reference_channel") or "Zelva"),
                        target_duration_s=float(body.get("target_duration_s") or 14.0),
                        voice=body.get("voice") or None,
                    )
                    self._send_json(proj)
                elif path == "/api/cinematic/approve":
                    cid = str(body.get("project_id", ""))
                    if not cid:
                        self._send_json({"error": "project_id required"}, status=400)
                        return
                    code, payload = controller.approve_cinematic(cid, approved=bool(body.get("approved", True)))
                    self._send_json(payload, status=code)
                elif path == "/api/cinematic/preview":
                    cid = str(body.get("project_id", ""))
                    if not cid:
                        self._send_json({"error": "project_id required"}, status=400)
                        return
                    ok, payload = controller.start_cinematic_render(cid, preview=True)
                    self._send_json(payload, status=200 if ok else 409)
                elif path == "/api/cinematic/render":
                    cid = str(body.get("project_id", ""))
                    if not cid:
                        self._send_json({"error": "project_id required"}, status=400)
                        return
                    ok, payload = controller.start_cinematic_render(
                        cid,
                        preview=False,
                        allow_unapproved=bool(body.get("allow_unapproved", True)),
                    )
                    self._send_json(payload, status=200 if ok else 409)
                else:
                    self._send_json({"error": "Unknown endpoint"}, status=404)
            except Exception as exc:
                self._send_json({"error": redact_secrets(str(exc))}, status=500)

    return DashboardHandler


class _QuietHTTPServer(ThreadingHTTPServer):
    def handle_error(self, request: Any, client_address: Any) -> None:
        import sys

        _, exc, _ = sys.exc_info()
        if isinstance(exc, (BrokenPipeError, ConnectionAbortedError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def create_dashboard_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: Path | None = None,
    output_dir: Path | None = None,
) -> tuple[ThreadingHTTPServer, DashboardController]:
    controller = DashboardController(db_path=db_path, output_dir=output_dir)
    server = _QuietHTTPServer((host, port), make_handler(controller))
    return server, controller


def serve_dashboard(host: str = "127.0.0.1", port: int = 8765) -> None:
    server, _ = create_dashboard_server(host=host, port=port)
    print(f"AI Shorts Studio Dashboard running at http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
