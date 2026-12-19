"""Stage 5 Gate: verify YouTube/Instagram dry-run publishers never upload without approval."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studio.config import CONFIG
from studio.models import MetadataBundle
from studio.publishers.instagram import publish_instagram_reel
from studio.publishers.youtube import publish_youtube_short


def _make_dummy_vertical_mp4(path: Path) -> None:
    subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=navy:s=1080x1920:r=30:d=26",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono",
            "-t",
            "26",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )


def test_dry_run_publishers(tmp_path: Path):
    mp4 = tmp_path / "dummy.mp4"
    _make_dummy_vertical_mp4(mp4)

    meta = MetadataBundle(
        youtube_title="Test Short #Shorts",
        youtube_description="Detailed test description for YouTube Shorts dry-run validation.",
        youtube_tags=["test", "shorts", "validation"],
        instagram_caption="Test Instagram Reels caption for dry-run verification #reels #shorts",
        hashtags=["#shorts", "#reels", "#facts", "#test"],
    )

    yt_res = publish_youtube_short(mp4, meta, tmp_path, confirm_publish=False)
    assert yt_res["status"] == "dry_run"
    yt_plan = json.loads(Path(yt_res["plan_path"]).read_text(encoding="utf-8"))
    assert yt_plan["mode"] == "dry_run"
    assert yt_plan["video_specs"]["width"] == 1080
    assert yt_plan["video_specs"]["height"] == 1920

    ig_res = publish_instagram_reel(mp4, meta, tmp_path, confirm_publish=False)
    assert ig_res["status"] == "manual_ready"
    assert (tmp_path / "instagram_caption.txt").exists()
    ig_plan = json.loads(Path(ig_res["plan_path"]).read_text(encoding="utf-8"))
    assert ig_plan["mode"] == "manual_only"
    assert ig_plan["video_specs"]["width"] == 1080
    assert ig_plan["video_specs"]["height"] == 1920


def test_readonly_secret_token_refresh_fallback(tmp_path: Path, monkeypatch):
    from dataclasses import replace
    from studio.publishers import youtube as yt_mod

    monkeypatch.setattr(yt_mod, "CONFIG", replace(yt_mod.CONFIG, credentials_dir=tmp_path / "creds"))
    ro_path = tmp_path / "readonly_mount" / "youtube_token.json"
    ro_path.parent.mkdir(parents=True, exist_ok=True)
    ro_path.write_text("{}", encoding="utf-8")

    orig_write_text = Path.write_text

    def fake_write_text(self: Path, data: str, *args, **kwargs):
        if self == ro_path:
            raise OSError("Read-only file system (/etc/secrets)")
        return orig_write_text(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fake_write_text)
    saved = yt_mod._save_refreshed_token(ro_path, '{"token":"refreshed_ok"}')
    assert saved is not None
    assert saved == tmp_path / "creds" / "youtube_token.json"
    assert "refreshed_ok" in saved.read_text(encoding="utf-8")


def test_expired_invalid_grant_raises_reauth_error(tmp_path: Path, monkeypatch):
    import json
    from dataclasses import replace
    import pytest
    from studio.publishers import youtube as yt_mod

    monkeypatch.setattr(yt_mod, "CONFIG", replace(yt_mod.CONFIG, credentials_dir=tmp_path / "creds"))
    sec = tmp_path / "creds" / "youtube_client_secrets.json"
    tok = tmp_path / "creds" / "youtube_token.json"
    sec.parent.mkdir(parents=True, exist_ok=True)
    sec.write_text('{"installed":{"client_id":"id","client_secret":"sec"}}', encoding="utf-8")
    tok.write_text(
        json.dumps(
            {
                "token": "dead",
                "refresh_token": "dead_ref",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "id",
                "client_secret": "sec",
                "scopes": ["https://www.googleapis.com/auth/youtube.upload"],
                "expiry": "2020-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    from google.auth.exceptions import RefreshError
    from google.oauth2.credentials import Credentials

    def bad_refresh(self, request):
        raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(Credentials, "refresh", bad_refresh)
    with pytest.raises(yt_mod.YouTubeReauthRequiredError, match="expired or was revoked"):
        yt_mod.authorize_youtube_client(client_secrets_path=sec, token_path=tok, interactive=False)
