# WORLD SHARDS teaser — TEASER branch

The teaser is isolated from the daily publication workflow and is initially manual-dispatch only.

## Output
- Vertical MP4, 720x1280, about 35 seconds
- JPEG thumbnail
- Strict 20/20 edition validation, including both AGORA blocks

## Personal Google Drive
Use rclone with a personal Google Drive OAuth configuration. The complete rclone.conf is stored as the GitHub Actions secret RCLONE_CONFIG_BASE64 (base64-encoded). The remote must be named gdrive. Destination folder: WORLD_SHARDS/TEASERS.

Never commit the OAuth token or rclone.conf to this repository.

## Required GitHub Secrets
- WORLD_SHARDS_FALLBACK_ENCRYPTION_KEY (or existing SUPABASE_SECRET_KEY) for decrypting the daily artifact
- RCLONE_CONFIG_BASE64 for Google Drive OAuth

The workflow requires the run ID of a successful daily publication workflow and the matching edition date. It does not publish an edition, send email, or modify main.
