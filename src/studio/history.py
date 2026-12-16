"""SQLite content_history.db: history, publishing_queue, publish_logs, and pause switch."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from studio.config import CONFIG
from studio.logger import redact_secrets


def get_ist_tz():
    try:
        return ZoneInfo(CONFIG.timezone_name)
    except Exception:
        return timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")


IST_TZ = get_ist_tz()

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "is", "are",
    "was", "were", "be", "been", "being", "that", "this", "it", "its", "for",
    "with", "as", "by", "from", "but", "not", "you", "your", "they", "their",
    "we", "our", "can", "will", "just", "than", "more", "most", "why", "how",
    "what", "when", "every", "one", "into", "about", "even", "only", "make",
    "around", "across", "during", "without", "within", "actually", "almost",
}


def now_ist_iso() -> str:
    return datetime.now(IST_TZ).isoformat()


def normalize_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def extract_entity_tokens(title: str, script: str) -> set[str]:
    """Capture non-stopword capitalized proper nouns and 4-digit years to catch variations."""
    caps = set(re.findall(r"\b[A-Z][a-z]{3,}\b", f"{title} {script}"))
    proper = {
        c.lower()
        for c in caps
        if c.lower() not in STOPWORDS
        and c.lower()
        not in {
            "when", "then", "once", "inside", "outside", "modern", "ancient", "combined",
            "meanwhile", "instead", "most", "without", "within", "because", "although",
            "every", "many", "some", "someone", "people", "scientists", "researchers",
            "engineers", "what", "where", "while", "today", "yesterday", "tomorrow",
        }
    }
    years = set(re.findall(r"\b1[0-9]{3}\b|\b20[0-2][0-9]\b", f"{title} {script}"))
    return proper | years


def compute_fingerprint(topic_slug: str, script_text: str) -> str:
    norm = " ".join(sorted(normalize_tokens(f"{topic_slug} {script_text}")))
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


class HistoryStore:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else CONFIG.history_db
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS content_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    concept_id TEXT UNIQUE NOT NULL,
                    topic_slug TEXT NOT NULL,
                    concept_title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    research_sources TEXT NOT NULL,
                    script TEXT NOT NULL,
                    creation_date TEXT NOT NULL,
                    production_status TEXT NOT NULL DEFAULT 'script_ready',
                    publishing_status TEXT NOT NULL DEFAULT 'unpublished',
                    fingerprint TEXT NOT NULL,
                    keywords_json TEXT NOT NULL,
                    entity_tokens_json TEXT NOT NULL,
                    output_dir TEXT DEFAULT '',
                    production_mode TEXT NOT NULL DEFAULT 'ai_shorts',
                    reference_channel TEXT NOT NULL DEFAULT '',
                    qc_status TEXT NOT NULL DEFAULT ''
                )
                """
            )
            for alter_stmt in (
                "ALTER TABLE content_history ADD COLUMN production_mode TEXT NOT NULL DEFAULT 'ai_shorts'",
                "ALTER TABLE content_history ADD COLUMN reference_channel TEXT NOT NULL DEFAULT ''",
                "ALTER TABLE content_history ADD COLUMN qc_status TEXT NOT NULL DEFAULT ''",
            ):
                try:
                    conn.execute(alter_stmt)
                except sqlite3.OperationalError:
                    pass
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ch_topic_slug ON content_history(topic_slug)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ch_fingerprint ON content_history(fingerprint)")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS publishing_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    concept_id TEXT UNIQUE NOT NULL,
                    topic_slug TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    mp4_path TEXT NOT NULL,
                    dated_folder TEXT NOT NULL,
                    scheduled_for TEXT NOT NULL,
                    youtube_status TEXT NOT NULL DEFAULT 'queued',
                    instagram_status TEXT NOT NULL DEFAULT 'manual_ready',
                    youtube_video_id TEXT DEFAULT '',
                    youtube_url TEXT DEFAULT '',
                    instagram_caption_path TEXT DEFAULT '',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 5,
                    next_retry_at TEXT DEFAULT NULL,
                    last_error TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    published_at TEXT DEFAULT ''
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_pq_yt_status ON publishing_queue(youtube_status)")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS publish_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    concept_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    message TEXT NOT NULL,
                    details_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS automation_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    paused INTEGER NOT NULL DEFAULT 0,
                    pause_reason TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO automation_state (id, paused, pause_reason, updated_at) VALUES (1, 0, '', ?)",
                (now_ist_iso(),),
            )

    # --- Automation Pause / Resume Switch ---
    def is_paused(self) -> tuple[bool, str]:
        with self._connect() as conn:
            row = conn.execute("SELECT paused, pause_reason FROM automation_state WHERE id = 1").fetchone()
        if not row:
            return False, ""
        return bool(row["paused"]), str(row["pause_reason"] or "")

    def set_paused(self, paused: bool, reason: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE automation_state SET paused = ?, pause_reason = ?, updated_at = ? WHERE id = 1",
                (1 if paused else 0, reason, now_ist_iso()),
            )
        self.log_event(
            "system",
            "automation",
            "paused" if paused else "resumed",
            reason or ("Automation paused" if paused else "Automation resumed"),
        )

    # --- Duplicate & Near-Duplicate Prevention ---
    def check_duplicate(
        self,
        topic_slug: str,
        concept_title: str,
        script_text: str,
        source_urls: list[str] | None = None,
        similarity_threshold: float = 0.40,
    ) -> tuple[bool, str | None]:
        """Reject exact duplicates and superficial variations (title, tokens, entities, URLs)."""
        fp = compute_fingerprint(topic_slug, script_text)
        cand_tokens = normalize_tokens(f"{concept_title} {script_text}")
        cand_entities = extract_entity_tokens(concept_title, script_text)
        cand_urls = {u.strip().lower() for u in (source_urls or []) if u.strip()}

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT concept_id, topic_slug, concept_title, research_sources, "
                "fingerprint, keywords_json, entity_tokens_json FROM content_history"
            ).fetchall()

        for row in rows:
            if row["topic_slug"] == topic_slug:
                return True, f"exact topic_slug match ({row['topic_slug']})"
            if row["fingerprint"] == fp:
                return True, f"exact fingerprint match ({row['concept_id']})"

            title_ratio = difflib.SequenceMatcher(
                None, concept_title.lower(), row["concept_title"].lower()
            ).ratio()
            if title_ratio >= 0.72:
                return True, f"near-duplicate title ({title_ratio:.2f}) with '{row['concept_title']}'"

            past_tokens = set(json.loads(row["keywords_json"]))
            if cand_tokens and past_tokens:
                jaccard = len(cand_tokens & past_tokens) / len(cand_tokens | past_tokens)
                if jaccard >= similarity_threshold:
                    return True, f"high script keyword overlap ({jaccard:.2f}) with {row['topic_slug']}"

            past_entities = set(json.loads(row["entity_tokens_json"]))
            shared_entities = cand_entities & past_entities
            if len(shared_entities) >= 3:
                return True, f"shared core entities {sorted(shared_entities)} with {row['topic_slug']}"

            if cand_urls:
                past_sources = json.loads(row["research_sources"])
                past_urls = {
                    (s["url"] if isinstance(s, dict) else str(s)).strip().lower()
                    for s in past_sources
                }
                if cand_urls & past_urls:
                    return True, f"shared research source URL with {row['topic_slug']}"

        return False, None

    def used_topic_slugs(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT topic_slug FROM content_history").fetchall()
        return {r["topic_slug"] for r in rows}

    def record_production(
        self,
        concept_id: str,
        topic_slug: str,
        concept_title: str,
        category: str,
        research_sources: list[dict] | list[str],
        script: str,
        creation_date: str | None = None,
        production_status: str = "script_ready",
        publishing_status: str = "unpublished",
        output_dir: str = "",
        production_mode: str = "ai_shorts",
        reference_channel: str = "",
        qc_status: str = "",
    ) -> None:
        fp = compute_fingerprint(topic_slug, script)
        tokens = sorted(normalize_tokens(f"{concept_title} {script}"))
        entities = sorted(extract_entity_tokens(concept_title, script))
        created = creation_date or datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO content_history (
                    concept_id, topic_slug, concept_title, category,
                    research_sources, script, creation_date,
                    production_status, publishing_status,
                    fingerprint, keywords_json, entity_tokens_json, output_dir,
                    production_mode, reference_channel, qc_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    concept_id,
                    topic_slug,
                    concept_title,
                    category,
                    json.dumps(research_sources),
                    script,
                    created,
                    production_status,
                    publishing_status,
                    fp,
                    json.dumps(tokens),
                    json.dumps(entities),
                    output_dir,
                    production_mode,
                    reference_channel,
                    qc_status,
                ),
            )

    def update_status(
        self,
        concept_id: str,
        production_status: str | None = None,
        publishing_status: str | None = None,
        output_dir: str | None = None,
        qc_status: str | None = None,
    ) -> None:
        fields: list[str] = []
        values: list[str] = []
        if production_status is not None:
            fields.append("production_status = ?")
            values.append(production_status)
        if publishing_status is not None:
            fields.append("publishing_status = ?")
            values.append(publishing_status)
        if output_dir is not None:
            fields.append("output_dir = ?")
            values.append(output_dir)
        if qc_status is not None:
            fields.append("qc_status = ?")
            values.append(qc_status)
        if not fields:
            return
        values.append(concept_id)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE content_history SET {', '.join(fields)} WHERE concept_id = ?",
                values,
            )

    def list_cinematic_history(self, limit: int = 30) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM content_history WHERE production_mode = 'cinematic_3d' "
                "ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # --- Publishing Queue & Duplicate Upload Protection ---
    def has_published_duplicate(
        self,
        concept_id: str,
        topic_slug: str,
        fingerprint: str,
        idempotency_key: str,
    ) -> tuple[bool, str | None]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT concept_id, youtube_video_id, youtube_url FROM publishing_queue
                WHERE youtube_status = 'published'
                  AND (concept_id = ? OR topic_slug = ? OR fingerprint = ? OR idempotency_key = ?)
                LIMIT 1
                """,
                (concept_id, topic_slug, fingerprint, idempotency_key),
            ).fetchone()
        if row:
            return True, f"Already published as {row['youtube_video_id']} ({row['youtube_url']})"
        return False, None

    def _get_existing_ig_status(self, conn: sqlite3.Connection, concept_id: str, default_ig: str = "manual_ready") -> str:
        q_row = conn.execute(
            "SELECT instagram_status FROM publishing_queue WHERE concept_id = ?", (concept_id,)
        ).fetchone()
        if q_row and q_row["instagram_status"] == "posted_manual":
            return "posted_manual"
        h_row = conn.execute(
            "SELECT publishing_status FROM content_history WHERE concept_id = ?", (concept_id,)
        ).fetchone()
        if h_row and "instagram:posted_manual" in (h_row["publishing_status"] or ""):
            return "posted_manual"
        if q_row and q_row["instagram_status"]:
            return str(q_row["instagram_status"])
        return default_ig

    def enqueue_video(
        self,
        concept_id: str,
        topic_slug: str,
        fingerprint: str,
        idempotency_key: str,
        mp4_path: str,
        dated_folder: str,
        scheduled_for: str,
        instagram_caption_path: str = "",
        max_attempts: int = 5,
        initial_youtube_status: str = "queued",
    ) -> None:
        is_dup, reason = self.has_published_duplicate(concept_id, topic_slug, fingerprint, idempotency_key)
        if is_dup:
            raise RuntimeError(f"Duplicate upload blocked before queueing: {reason}")
        now = now_ist_iso()
        with self._connect() as conn:
            ig_st = self._get_existing_ig_status(conn, concept_id, default_ig="manual_ready")
            conn.execute(
                """
                INSERT INTO publishing_queue (
                    concept_id, topic_slug, fingerprint, idempotency_key,
                    mp4_path, dated_folder, scheduled_for,
                    youtube_status, instagram_status, instagram_caption_path,
                    attempts, max_attempts, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                ON CONFLICT(concept_id) DO UPDATE SET
                    mp4_path = excluded.mp4_path,
                    scheduled_for = excluded.scheduled_for,
                    instagram_caption_path = excluded.instagram_caption_path,
                    instagram_status = CASE
                        WHEN publishing_queue.instagram_status = 'posted_manual' THEN 'posted_manual'
                        ELSE excluded.instagram_status
                    END,
                    updated_at = excluded.updated_at
                """,
                (
                    concept_id,
                    topic_slug,
                    fingerprint,
                    idempotency_key,
                    mp4_path,
                    dated_folder,
                    scheduled_for,
                    initial_youtube_status,
                    ig_st,
                    instagram_caption_path,
                    max_attempts,
                    now,
                    now,
                ),
            )
        self.update_status(
            concept_id,
            production_status="validated_ready",
            publishing_status=f"youtube:{initial_youtube_status} | instagram:{ig_st}",
        )
        self.log_event(
            concept_id,
            "queue",
            "enqueued" if initial_youtube_status == "queued" else "manual_ready",
            f"YouTube={initial_youtube_status} ({scheduled_for}); Instagram={ig_st}",
        )

    def get_due_youtube_jobs(self, now_iso: str | None = None, include_dry_run: bool = False) -> list[dict]:
        cutoff = now_iso or now_ist_iso()
        statuses = "('queued', 'retry_wait', 'dry_run_ready')" if include_dry_run else "('queued', 'retry_wait')"
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM publishing_queue
                WHERE youtube_status IN {statuses}
                  AND scheduled_for <= ?
                  AND (next_retry_at IS NULL OR next_retry_at <= ?)
                  AND attempts < max_attempts
                ORDER BY scheduled_for ASC, id ASC
                """,
                (cutoff, cutoff),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_queue_item(self, concept_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM publishing_queue WHERE concept_id = ?", (concept_id,)).fetchone()
        return dict(row) if row else None

    def mark_youtube_success(
        self,
        concept_id: str,
        video_id: str,
        url: str,
        dry_run: bool = False,
    ) -> None:
        now = now_ist_iso()
        yt_status = "dry_run_ready" if dry_run else "published"
        pub_at = "" if dry_run else now
        with self._connect() as conn:
            ig_st = self._get_existing_ig_status(conn, concept_id, default_ig="manual_ready")
            conn.execute(
                """
                UPDATE publishing_queue
                SET youtube_status = ?, youtube_video_id = ?, youtube_url = ?,
                    last_error = '', next_retry_at = NULL,
                    attempts = CASE WHEN ? THEN attempts ELSE attempts + 1 END,
                    updated_at = ?, published_at = ?
                WHERE concept_id = ?
                """,
                (yt_status, video_id, url, 1 if dry_run else 0, now, pub_at, concept_id),
            )
        self.update_status(
            concept_id,
            publishing_status=f"youtube:{yt_status} | instagram:{ig_st}",
        )
        self.log_event(
            concept_id,
            "youtube",
            "dry_run" if dry_run else "upload_success",
            f"YouTube {yt_status}: id={video_id} url={url}",
            {"video_id": video_id, "url": url, "dry_run": dry_run},
        )

    def mark_youtube_retry(
        self,
        concept_id: str,
        error_msg: str,
        next_retry_at: str,
        event_type: str = "upload_retry",
    ) -> None:
        clean_err = redact_secrets(error_msg)[:500]
        now = now_ist_iso()
        with self._connect() as conn:
            ig_st = self._get_existing_ig_status(conn, concept_id, default_ig="manual_ready")
            conn.execute(
                """
                UPDATE publishing_queue
                SET youtube_status = 'retry_wait',
                    attempts = attempts + 1,
                    next_retry_at = ?,
                    last_error = ?,
                    updated_at = ?
                WHERE concept_id = ?
                """,
                (next_retry_at, clean_err, now, concept_id),
            )
        self.update_status(concept_id, publishing_status=f"youtube:retry_wait | instagram:{ig_st}")
        self.log_event(concept_id, "youtube", event_type, clean_err, {"next_retry_at": next_retry_at})

    def mark_youtube_failed(self, concept_id: str, error_msg: str, status: str = "failed") -> None:
        clean_err = redact_secrets(error_msg)[:500]
        now = now_ist_iso()
        with self._connect() as conn:
            ig_st = self._get_existing_ig_status(conn, concept_id, default_ig="manual_ready")
            conn.execute(
                """
                UPDATE publishing_queue
                SET youtube_status = ?, last_error = ?, next_retry_at = NULL, updated_at = ?
                WHERE concept_id = ?
                """,
                (status, clean_err, now, concept_id),
            )
        self.update_status(concept_id, publishing_status=f"youtube:{status} | instagram:{ig_st}")
        self.log_event(concept_id, "youtube", "upload_error", clean_err)

    def log_event(
        self,
        concept_id: str,
        platform: str,
        event_type: str,
        message: str,
        details: dict | None = None,
    ) -> None:
        clean_msg = redact_secrets(message)
        clean_details = redact_secrets(json.dumps(details or {}))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO publish_logs (concept_id, platform, event_type, message, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (concept_id, platform, event_type, clean_msg, clean_details, now_ist_iso()),
            )

    def list_recent(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT concept_id, topic_slug, concept_title, category, research_sources, "
                "script, creation_date, production_status, publishing_status, output_dir, "
                "production_mode, reference_channel, qc_status "
                "FROM content_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_queue(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM publishing_queue ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def list_logs(self, limit: int = 30) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM publish_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
