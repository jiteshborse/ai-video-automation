# Windows Task Scheduler & Daily Automation Guide

## 1. Timezone Check (`Asia/Kolkata`)
Confirm Windows is set to **(UTC+05:30) Chennai, Kolkata, Mumbai, New Delhi**:
```powershell
tzutil /g
# Should print: India Standard Time
```
All queue timestamps inside `data\content_history.db` also explicitly use `Asia/Kolkata` via Python's `zoneinfo`.

## 2. One-Time Official YouTube OAuth2 Setup
1. In Google Cloud Console, enable **YouTube Data API v3**.
2. Create an **OAuth 2.0 Client ID** (Application type: **Desktop app**).
3. Download the JSON file and save it at:
   `D:\AI-Shorts-Studio\credentials\youtube_client_secrets.json`
4. Copy `.env.example` to `.env` (never commit `.env` or `credentials/`).
5. Run the one-time browser authorization:
   ```powershell
   D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli auth-youtube
   ```
   This saves your refreshable OAuth token at `D:\AI-Shorts-Studio\credentials\youtube_token.json`.

## 3. Register Daily Scheduled Tasks (PowerShell)
### Live YouTube Upload Mode (Default — Direct Shorts Upload with Title, Description, Tags & Hashtags)
```powershell
powershell -ExecutionPolicy Bypass -File D:\AI-Shorts-Studio\scripts\register_tasks.ps1
```
*(Uploads as `public` by default; pass `-Privacy private` or `-Privacy unlisted` if desired, or pass `-DryRun` to simulate without uploading.)*

## 4. Pause / Resume Switch & Queue Inspection
Pause or resume all scheduled production and publishing immediately without modifying Task Scheduler:
```powershell
# Pause automation
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli automation pause --reason "Vacation"

# Resume automation
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli automation resume

# Check status, queue, and logs
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli automation status
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli automation queue
D:\AI-Shorts-Studio\.venv\Scripts\python.exe -m studio.cli automation logs
```

## 5. Manual Instagram Posting Workflow
Every daily production saves inside `D:\AI-Shorts-Studio\output\YYYY-MM-DD\<concept_id>\`:
- `final_short.mp4` — ready-to-upload 1080x1920 @ 30fps vertical video
- `instagram_caption.txt` — ready-to-copy engaging caption, call-to-action, and hashtags

## 6. Offline & Retry Behavior
- If the laptop is offline or asleep at `2:30 PM` IST, `AI-Shorts-Publish-Retry` (every 30 min, `StartWhenAvailable` enabled) automatically retries once connectivity returns.
- Transient network or HTTP `429/5xx` errors retry with exponential backoff (`max_attempts = 5`).
- Duplicate uploads are blocked via `idempotency_key`, `topic_slug`, `fingerprint`, and `youtube_video_id` checks in `content_history.db`.
