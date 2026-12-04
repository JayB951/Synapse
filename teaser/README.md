# WORLD SHARDS teaser — TEASER branch

The teaser is isolated from the daily publication workflow. Its first version is manually dispatched only.

## Output
- Vertical MP4, 720x1280, about 35 seconds
- JPEG thumbnail
- Strict 20/20 edition validation, including both AGORA blocks
- The source must be a successful daily edition run from main

## Personal Google Drive setup (one-time)

1. Install rclone on your Windows computer: https://rclone.org/downloads/
2. Open PowerShell and run: rclone config
3. Choose n (new remote), name it gdrive, then select Google Drive (drive).
4. Leave client ID and client secret empty for the first setup, choose full Drive access (drive), leave root folder and service-account file empty, and complete the browser sign-in with your personal Google account.
5. Confirm the remote works with: rclone lsd gdrive:
6. Find the config file with: rclone config file
7. In PowerShell, copy the config file as one Base64 string to the clipboard (replace the path with the one reported above):

   [Convert]::ToBase64String([IO.File]::ReadAllBytes("$env:APPDATA\rclone\rclone.conf")) | Set-Clipboard

8. In GitHub, open JayB951/Synapse → Settings → Secrets and variables → Actions → New repository secret. Name it RCLONE_CONFIG_BASE64 and paste the clipboard content.

The OAuth token is private. Never commit rclone.conf, paste it into chat, or put it in workflow logs. If rclone reports that its config is stored elsewhere, use the exact path reported by rclone config file in step 7.

## Required GitHub Secrets
- WORLD_SHARDS_FALLBACK_ENCRYPTION_KEY (or existing SUPABASE_SECRET_KEY): decrypts the encrypted daily edition artifact
- RCLONE_CONFIG_BASE64: the Base64-encoded rclone config containing the personal Google Drive OAuth token

## Manual run
Open Actions → WORLD SHARDS - Teaser (TEASER branch only) → Run workflow. Select the TEASER branch, enter the successful daily workflow run ID from main and the matching edition date (YYYY-MM-DD).

The output is uploaded to:
WORLD_SHARDS/TEASERS/YYYY/MM-DD/

This workflow does not publish an edition, send email, or modify main. It does not run automatically yet; automatic triggering will be a separate, explicitly reviewed change.

## Trigger without touching main

GitHub only exposes workflow_dispatch reliably when the workflow file is also present on the default branch. To preserve the strict no-main-changes rule, this project uses a TEASER-branch-only push trigger instead.

When ready, create or update teaser/request.json on the TEASER branch with the successful daily run ID and matching edition date:

    {
      "source_run_id": "47358996020",
      "edition_date": "2026-12-04"
    }

Commit that file to TEASER. Only that path triggers the teaser workflow. The run is rejected unless the source run succeeded on main and is the daily edition workflow. The decrypted archive is independently checked for a complete 20/20 edition before rendering.
