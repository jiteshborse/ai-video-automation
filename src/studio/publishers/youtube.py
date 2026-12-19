"""YouTube Shorts OAuth2 uploader (YouTube Data API v3) with retry & dry-run safety."""

from __future__ import annotations

import json
import os
import socket
import tempfile
from pathlib import Path
from typing import Any

from studio.config import CONFIG
from studio.models import MetadataBundle
from studio.video import probe_video, verify_production_completeness

TRANSIENT_HTTP_STATUSES = {429, 500, 502, 503, 504}


class TransientUploadError(RuntimeError):
    """Raised on temporary network, offline, or 5xx/rate-limit API failures."""


class YouTubeReauthRequiredError(RuntimeError):
    """Raised when OAuth refresh_token is expired, revoked (invalid_grant), or missing."""


def _is_permanent_oauth_error(exc: Exception) -> bool:
    name = exc.__class__.__name__.lower()
    msg = str(exc).lower()
    return (
        "invalid_grant" in msg
        or "expired or revoked" in msg
        or "unauthorized_client" in msg
        or "deleted_client" in msg
        or "invalid_client" in msg
        or ("refresherror" in name and ("invalid" in msg or "revoked" in msg or "expired" in msg))
    )


def get_youtube_auth_status() -> dict[str, Any]:
    """Return non-secret OAuth file presence & refresh readiness."""
    secrets_p, token_p = _resolve_credential_paths()
    secrets_ok = secrets_p.exists() or bool(os.getenv("YOUTUBE_CLIENT_SECRETS_JSON", "").strip())
    token_ok = token_p.exists() or bool(os.getenv("YOUTUBE_TOKEN_JSON", "").strip())
    has_refresh = False
    try:
        if token_p.exists():
            data = json.loads(token_p.read_text(encoding="utf-8"))
            has_refresh = bool(data.get("refresh_token"))
        elif os.getenv("YOUTUBE_TOKEN_JSON", "").strip():
            data = json.loads(os.getenv("YOUTUBE_TOKEN_JSON", ""))
            has_refresh = bool(data.get("refresh_token"))
    except Exception:
        has_refresh = False
    return {
        "secrets_present": secrets_ok,
        "token_present": token_ok,
        "has_refresh_token": has_refresh,
    }


def is_online(host: str = "www.googleapis.com", port: int = 443, timeout: float = 3.0) -> bool:
    """Lightweight TCP connectivity check before attempting YouTube API calls."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _validate_short_video(mp4_path: Path) -> dict:
    if not mp4_path.exists():
        raise FileNotFoundError(f"Video file not found: {mp4_path}")
    info = probe_video(mp4_path)
    video_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    if not video_streams:
        raise ValueError("No video stream found in MP4.")
    vs = video_streams[0]
    w, h = int(vs["width"]), int(vs["height"])
    dur = float(info["format"]["duration"])
    if h <= w:
        raise ValueError(f"YouTube Shorts requires vertical video (got {w}x{h}).")
    if dur > 60.0:
        raise ValueError(f"YouTube Shorts duration must be <= 60s (got {dur:.2f}s).")
    return {"width": w, "height": h, "duration_s": dur}


def _resolve_one_path(env_key: str, filename: str, prefer_writable: bool = False) -> Path:
    writable_default = CONFIG.credentials_dir / filename
    render_secret = Path("/etc/secrets") / filename
    raw_env = os.getenv(env_key, "").strip()
    env_path = Path(raw_env) if raw_env else None
    if env_path and not env_path.is_absolute():
        env_path = CONFIG.root_dir / env_path

    candidates: list[Path] = []
    if prefer_writable:
        candidates.append(writable_default)
    if env_path is not None:
        candidates.append(env_path)
    if not prefer_writable:
        candidates.append(writable_default)
    candidates.append(render_secret)

    for cand in candidates:
        if cand.exists():
            return cand
    return env_path or writable_default


def _resolve_credential_paths() -> tuple[Path, Path]:
    secrets = _resolve_one_path("YOUTUBE_CLIENT_SECRETS_PATH", "youtube_client_secrets.json", prefer_writable=False)
    token = _resolve_one_path("YOUTUBE_TOKEN_PATH", "youtube_token.json", prefer_writable=True)
    return secrets, token


def _save_refreshed_token(token_p: Path, token_json: str) -> Path | None:
    """Persist refreshed OAuth JSON, falling back if token_p is read-only (e.g. /etc/secrets on Render)."""
    targets = [
        token_p,
        CONFIG.credentials_dir / "youtube_token.json",
        Path(tempfile.gettempdir()) / "youtube_token.json",
    ]
    for tgt in targets:
        try:
            tgt.parent.mkdir(parents=True, exist_ok=True)
            tgt.write_text(token_json, encoding="utf-8")
            return tgt
        except OSError:
            continue
    return None


def authorize_youtube_client(
    client_secrets_path: Path | None = None,
    token_path: Path | None = None,
    interactive: bool = True,
) -> Any:
    """Authorize official YouTube Data API v3 OAuth2 client without exposing secrets."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    def_secrets, def_token = _resolve_credential_paths()
    secrets_p = client_secrets_path or def_secrets
    token_p = token_path or def_token

    scopes = ["https://www.googleapis.com/auth/youtube.upload"]
    creds = None
    env_token_json = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()
    if token_p.exists():
        creds = Credentials.from_authorized_user_file(str(token_p), scopes)
    elif env_token_json:
        creds = Credentials.from_authorized_user_info(json.loads(env_token_json), scopes)
    elif not secrets_p.exists() and not os.getenv("YOUTUBE_CLIENT_SECRETS_JSON", "").strip():
        raise FileNotFoundError(
            f"YouTube OAuth client secrets file missing at {secrets_p}. "
            "Place your Google Cloud OAuth Desktop JSON there, upload it to Render Secret Files (/etc/secrets/youtube_client_secrets.json), or configure YOUTUBE_CLIENT_SECRETS_PATH."
        )

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as exc:
                if _is_permanent_oauth_error(exc):
                    if interactive:
                        creds = None
                    else:
                        raise YouTubeReauthRequiredError(
                            "YouTube OAuth token expired or was revoked (unverified Google Cloud 'Testing' apps expire refresh tokens after 7 days). "
                            "Click 'Re-auth YouTube' in the dashboard or run `.venv\\Scripts\\python.exe -m studio.cli auth-youtube` (and publish OAuth Consent Screen to Production in Google Cloud Console to prevent 7-day expiry)."
                        ) from exc
                else:
                    raise TransientUploadError(f"OAuth token refresh failed temporarily: {exc}") from exc

        if not creds or not creds.valid:
            if interactive:
                env_secrets_json = os.getenv("YOUTUBE_CLIENT_SECRETS_JSON", "").strip()
                if secrets_p.exists():
                    flow = InstalledAppFlow.from_client_secrets_file(str(secrets_p), scopes)
                elif env_secrets_json:
                    flow = InstalledAppFlow.from_client_secrets_config(json.loads(env_secrets_json), scopes)
                else:
                    raise FileNotFoundError(f"YouTube OAuth client secrets file missing at {secrets_p}.")
                creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
            else:
                raise YouTubeReauthRequiredError(
                    f"No valid OAuth token at {token_p}. Click 'Re-auth YouTube' in the dashboard or run `.venv\\Scripts\\python.exe -m studio.cli auth-youtube`."
                )
        _save_refreshed_token(token_p, creds.to_json())

    return build("youtube", "v3", credentials=creds, cache_discovery=False)


CATEGORY_TO_YT_ID = {
    "Science Explained": "28",  # Science & Technology
    "Strange History": "27",    # Education
    "Mysteries": "27",          # Education
    "Business Stories": "27",   # Education
    "Survival Scenarios": "27", # Education
}


def _build_youtube_tags(metadata: MetadataBundle) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for raw in list(metadata.youtube_tags) + [h.lstrip("#") for h in metadata.hashtags]:
        tag = raw.strip().lower()
        if tag and tag not in seen:
            seen.add(tag)
            merged.append(tag)
    # YouTube Data API v3 caps total tag character length at 500
    out: list[str] = []
    total_len = 0
    for t in merged:
        if total_len + len(t) + 1 > 480:
            break
        out.append(t)
        total_len += len(t) + 1
    return out


def publish_youtube_short(
    mp4_path: Path,
    metadata: MetadataBundle,
    out_dir: Path,
    privacy_status: str | None = None,
    confirm_publish: bool = False,
    verify_complete: bool = True,
    category: str | None = None,
    youtube_service: Any | None = None,
    client_secrets_path: Path | None = None,
    token_path: Path | None = None,
) -> dict:
    """Prepare or upload a YouTube Short via official OAuth2 Data API v3."""
    if verify_complete and (out_dir / "concept_package.json").exists():
        verify_production_completeness(out_dir, preview=False)
    specs = _validate_short_video(mp4_path)

    privacy = privacy_status or os.getenv("YOUTUBE_DEFAULT_PRIVACY", "public")
    def_secrets, def_token = _resolve_credential_paths()
    secrets_p = client_secrets_path or def_secrets
    token_p = token_path or def_token

    yt_description = metadata.youtube_description.strip()
    for tag in metadata.hashtags:
        if tag not in yt_description:
            yt_description = f"{yt_description} {tag}"
    if "#Shorts" not in yt_description and "#shorts" not in yt_description:
        yt_description = f"{yt_description} #Shorts"

    body = {
        "snippet": {
            "title": metadata.youtube_title[:100],
            "description": yt_description[:5000],
            "tags": _build_youtube_tags(metadata),
            "categoryId": CATEGORY_TO_YT_ID.get(category or "", "27"),
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en-US",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
            "publicStatsViewable": True,
        },
    }

    receipt_path = out_dir / "youtube_publish_plan.json"
    plan = {
        "platform": "youtube_shorts",
        "mode": "live" if confirm_publish else "dry_run",
        "video_file": str(mp4_path),
        "video_specs": specs,
        "client_secrets_present": secrets_p.exists(),
        "token_present": token_p.exists(),
        "request_body": body,
    }
    receipt_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    if not confirm_publish:
        return {
            "status": "dry_run",
            "video_id": f"dryrun-{mp4_path.parent.name[:16]}",
            "youtube_url": "",
            "message": "Dry-run only. No upload performed without explicit approval (--confirm-publish).",
            "plan_path": str(receipt_path),
        }

    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    if youtube_service is None:
        youtube_service = authorize_youtube_client(
            client_secrets_path=secrets_p,
            token_path=token_p,
            interactive=False,
        )

    try:
        media = MediaFileUpload(str(mp4_path), chunksize=4 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        request = youtube_service.videos().insert(part="snippet,status", body=body, media_body=media)
        response = None
        while response is None:
            _, response = request.next_chunk()
    except HttpError as exc:
        status_code = getattr(exc.resp, "status", 0)
        if status_code in TRANSIENT_HTTP_STATUSES:
            raise TransientUploadError(f"YouTube HTTP {status_code}: {exc}") from exc
        raise
    except (ConnectionError, TimeoutError, OSError) as exc:
        raise TransientUploadError(f"Network error during YouTube upload: {exc}") from exc

    video_id = str(response.get("id", ""))
    youtube_url = f"https://www.youtube.com/shorts/{video_id}" if video_id else ""
    return {
        "status": "uploaded",
        "video_id": video_id,
        "youtube_url": youtube_url,
        "privacy": privacy,
        "plan_path": str(receipt_path),
    }
