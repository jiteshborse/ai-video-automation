"""Daily production & YouTube publishing queue orchestrator (Asia/Kolkata schedule)."""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from studio.audio import mix_audio_track
from studio.captions import save_caption_artifacts
from studio.config import CONFIG
from studio.creative import generate_daily_concept, save_dated_production
from studio.history import HistoryStore, get_ist_tz, now_ist_iso
from studio.logger import get_automation_logger
from studio.models import validate_production_json
from studio.publishers.instagram import export_instagram_manual_bundle
from studio.publishers.youtube import (
    TransientUploadError,
    YouTubeReauthRequiredError,
    is_online,
    publish_youtube_short,
)
from studio.video import render_video, verify_production_completeness
from studio.voiceover import generate_voiceover

IST_TZ = get_ist_tz()


def today_ist_publish_iso(hhmm: str = CONFIG.daily_publish_hhmm) -> str:
    hh, mm = (int(x) for x in hhmm.split(":"))
    now_ist = datetime.now(IST_TZ)
    sched = now_ist.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return sched.isoformat()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_daily_production(
    store: HistoryStore | None = None,
    category: str | None = None,
    topic_hint: str | None = None,
    style: str | None = None,
    speed: float | None = None,
    require_live_research: bool = False,
    output_root: Path | None = None,
    scheduled_publish_iso: str | None = None,
    ignore_pause: bool = False,
    auto_queue_youtube: bool = True,
) -> dict:
    """Run daily 09:00 IST concept -> render -> completeness verification -> queue."""
    CONFIG.ensure_dirs()
    db = store or HistoryStore()
    log = get_automation_logger()

    paused, reason = db.is_paused()
    if paused and not ignore_pause:
        msg = f"Daily production skipped: automation is paused ({reason or 'no reason given'})"
        log.info(msg)
        db.log_event("system", "production", "skipped_paused", msg)
        return {"status": "paused", "reason": reason}

    now_ist = datetime.now(IST_TZ)
    log.info("Starting daily production run (Asia/Kolkata=%s)", now_ist.isoformat())

    try:
        pkg = generate_daily_concept(
            history=db,
            category=category,
            topic_hint=topic_hint,
            style=style,
            output_root=output_root,
            require_live_research=require_live_research,
            record=True,
            save_files=True,
        )
        prod_dir = Path(pkg.dated_folder)
        pkg_json_path = save_dated_production(pkg)
        validated = validate_production_json(pkg_json_path)

        timing = generate_voiceover(validated, prod_dir, voice=validated.voice, speed=speed)
        save_dated_production(validated)
        chunks_path, _ = save_caption_artifacts(timing, prod_dir)

        mixed_audio = mix_audio_track(
            vo_wav=prod_dir / "vo.wav",
            scenes=validated.storyboard,
            music_mood=validated.music_mood,
            duration_s=float(timing["duration_s"]),
            out_audio_path=prod_dir / "mixed_audio.m4a",
            timing_payload=timing,
        )

        out_mp4 = prod_dir / "final_short.mp4"
        render_info = render_video(
            concept=validated,
            timing_payload=timing,
            captions_chunks_path=chunks_path,
            mixed_audio_path=mixed_audio,
            out_mp4_path=out_mp4,
            make_sheet=True,
            preview=False,
        )

        # Verify visuals, audio, subtitles, and 25-30s 1080x1920 completeness
        completeness = verify_production_completeness(prod_dir, preview=False)

        # Export manual Instagram bundle (never auto-uploads)
        ig_bundle = export_instagram_manual_bundle(out_mp4, validated.metadata, prod_dir)

        # Register rendered MP4 (queued for 14:30 auto-publish ONLY when auto_queue_youtube=True)
        mp4_hash = _sha256_file(out_mp4)
        idempotency_key = hashlib.sha256(f"{validated.concept_id}:{mp4_hash}".encode()).hexdigest()
        sched_iso = scheduled_publish_iso or today_ist_publish_iso()
        init_yt_status = "queued" if auto_queue_youtube else "manual_ready"
        db.enqueue_video(
            concept_id=validated.concept_id,
            topic_slug=validated.topic_slug,
            fingerprint=validated.fingerprint,
            idempotency_key=idempotency_key,
            mp4_path=str(out_mp4),
            dated_folder=str(prod_dir),
            scheduled_for=sched_iso,
            instagram_caption_path=ig_bundle["caption_path"],
            initial_youtube_status=init_yt_status,
        )

        log.info(
            "Production verified (%s): concept_id=%s duration=%.2fs scheduled_for=%s",
            init_yt_status,
            validated.concept_id,
            completeness["video"]["duration_s"],
            sched_iso,
        )
        return {
            "status": "queued" if auto_queue_youtube else "manual_ready",
            "concept_id": validated.concept_id,
            "category": validated.category,
            "visual_style": render_info["visual_style"],
            "dated_folder": str(prod_dir),
            "mp4_path": str(out_mp4),
            "instagram_caption_path": ig_bundle["caption_path"],
            "scheduled_for": sched_iso,
            "completeness": completeness,
        }
    except Exception as exc:
        log.exception("Daily production failed: %s", exc)
        db.log_event("system", "production", "production_error", str(exc))
        raise


def run_publish_queue(
    store: HistoryStore | None = None,
    confirm_publish: bool = False,
    privacy_status: str | None = None,
    now_iso: str | None = None,
    online_check_fn: Callable[[], bool] = is_online,
    youtube_service: Any | None = None,
    client_secrets_path: Path | None = None,
    token_path: Path | None = None,
) -> dict:
    """Process due YouTube queue items with offline deferral, retries, and dedup guard."""
    CONFIG.ensure_dirs()
    db = store or HistoryStore()
    log = get_automation_logger()

    paused, reason = db.is_paused()
    if paused:
        msg = f"Publishing queue skipped: automation is paused ({reason or 'no reason given'})"
        log.info(msg)
        db.log_event("system", "youtube", "skipped_paused", msg)
        return {"status": "paused", "reason": reason, "processed": []}

    cutoff = now_iso or now_ist_iso()
    due_jobs = db.get_due_youtube_jobs(now_iso=cutoff, include_dry_run=confirm_publish)
    if not due_jobs:
        log.info("No due YouTube publishing jobs at %s", cutoff)
        return {"status": "idle", "processed": []}

    results: list[dict] = []
    for job in due_jobs:
        cid = job["concept_id"]
        prod_dir = Path(job["dated_folder"])
        mp4_path = Path(job["mp4_path"])

        # 1. Prevent duplicate uploads
        is_dup, dup_reason = db.has_published_duplicate(
            cid, job["topic_slug"], job["fingerprint"], job["idempotency_key"]
        )
        if is_dup:
            msg = f"Duplicate upload prevented for {cid}: {dup_reason}"
            log.warning(msg)
            db.mark_youtube_failed(cid, msg, status="duplicate_blocked")
            results.append({"concept_id": cid, "status": "duplicate_blocked", "reason": dup_reason})
            continue

        # 2. Never publish an incomplete or invalid video
        try:
            verify_production_completeness(prod_dir, preview=False)
            pkg = validate_production_json(prod_dir / "concept_package.json")
        except Exception as exc:
            msg = f"Incomplete/invalid video blocked from publishing ({cid}): {exc}"
            log.error(msg)
            db.mark_youtube_failed(cid, msg, status="skipped_incomplete")
            results.append({"concept_id": cid, "status": "skipped_incomplete", "error": str(exc)})
            continue

        # 3. Offline check before live upload (retry immediately once back online)
        if confirm_publish and not online_check_fn():
            retry_at = now_ist_iso()
            msg = "Laptop offline at publishing time; deferred for retry when online."
            log.warning("%s (%s)", msg, cid)
            db.mark_youtube_retry(cid, msg, next_retry_at=retry_at, event_type="offline_defer")
            results.append({"concept_id": cid, "status": "retry_wait", "reason": "offline"})
            continue

        # 4. Dry-run or Live OAuth2 YouTube Data API v3 upload with safe retry
        try:
            res = publish_youtube_short(
                mp4_path=mp4_path,
                metadata=pkg.metadata,
                out_dir=prod_dir,
                privacy_status=privacy_status,
                confirm_publish=confirm_publish,
                verify_complete=False,  # Already verified above
                category=pkg.category,
                youtube_service=youtube_service,
                client_secrets_path=client_secrets_path,
                token_path=token_path,
            )
            db.mark_youtube_success(
                concept_id=cid,
                video_id=res.get("video_id", ""),
                url=res.get("youtube_url", ""),
                dry_run=not confirm_publish,
            )
            log.info(
                "YouTube %s complete: concept=%s video_id=%s url=%s",
                res["status"],
                cid,
                res.get("video_id", ""),
                res.get("youtube_url", ""),
            )
            results.append({"concept_id": cid, **res})
        except YouTubeReauthRequiredError as exc:
            msg = str(exc)
            log.error("YouTube re-authorization required for %s: %s", cid, msg)
            db.mark_youtube_failed(cid, msg, status="reauth_required")
            results.append({"concept_id": cid, "status": "reauth_required", "error": msg})
        except TransientUploadError as exc:
            attempts_next = int(job["attempts"]) + 1
            if attempts_next >= int(job["max_attempts"]):
                msg = f"Max retry attempts ({job['max_attempts']}) exhausted: {exc}"
                log.error("%s (%s)", msg, cid)
                db.mark_youtube_failed(cid, msg, status="failed")
                results.append({"concept_id": cid, "status": "failed", "error": msg})
            else:
                backoff_s = min(1800, 60 * (2 ** int(job["attempts"]))) + random.randint(5, 25)
                next_dt = datetime.now(IST_TZ) + timedelta(seconds=backoff_s)
                db.mark_youtube_retry(cid, str(exc), next_retry_at=next_dt.isoformat())
                log.warning("Transient failure for %s, scheduled retry at %s: %s", cid, next_dt.isoformat(), exc)
                results.append({"concept_id": cid, "status": "retry_wait", "next_retry_at": next_dt.isoformat()})
        except Exception as exc:
            log.exception("Permanent YouTube upload error for %s: %s", cid, exc)
            db.mark_youtube_failed(cid, str(exc), status="failed")
            results.append({"concept_id": cid, "status": "failed", "error": str(exc)})

    return {"status": "processed", "processed": results}
