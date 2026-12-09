"""Restore today's durable edition artifact from an earlier daily workflow run.

The archive is the email outbox: no database access is required to retry delivery.
A delivery receipt prevents the same edition from being sent again after success.
"""
import io
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)
from zipfile import ZipFile

from zoneinfo import ZoneInfo

from artifact_crypto import decrypt_bytes

LOGGER = logging.getLogger("world-shards-archive-restore")
TIMEZONE = ZoneInfo("Europe/Budapest")
API_ROOT = "https://api.github.com"


class SafeGitHubRedirectHandler(HTTPRedirectHandler):
    """Do not forward the GitHub bearer token to a different host on artifact redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urlparse(req.full_url).netloc != urlparse(newurl).netloc:
            redirected.remove_header("Authorization")
            redirected.remove_header("authorization")
        return redirected


def api_get(url, token):
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "world-shards-reliability",
        },
    )
    opener = build_opener(SafeGitHubRedirectHandler)
    with opener.open(request, timeout=30) as response:
        return response.read()


def write_outputs(**values):
    output_path = os.getenv("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as output:
        for key, value in values.items():
            output.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")


def budapest_run_date(created_at):
    """Convert GitHub's UTC timestamp to the edition's Budapest-local calendar date."""
    parsed = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    return parsed.astimezone(TIMEZONE).date().isoformat()


def restore_quota_markers(bundle, run_date, today, target_dir=None):
    """Restore provider quota markers only from runs on today's Budapest-local date."""
    if run_date != today:
        return
    target_dir = Path(target_dir or ".")
    for quota_filename, provider_label in (
        (".world-shards-gemini-quota-exhausted", "Gemini"),
        (".world-shards-groq-quota-exhausted", "Groq"),
        (".world-shards-cloudflare-quota-exhausted", "Cloudflare Workers AI"),
    ):
        quota_member = next(
            (name for name in bundle.namelist() if Path(name).name == quota_filename),
            None,
        )
        if quota_member:
            quota_flag = target_dir / quota_filename
            if not quota_flag.exists():
                quota_flag.write_text(
                    bundle.read(quota_member).decode("utf-8", errors="replace")[:1000],
                    encoding="utf-8",
                )
                LOGGER.warning(
                    "A mai korábbi futás %s-kvótakorlátját visszaállítottam; "
                    "a további %s API-kérések ma tiltva lesznek.",
                    provider_label, provider_label,
                )


def restore_today_archive():
    today = datetime.now(TIMEZONE).date().isoformat()
    force_override = os.getenv("WORLD_SHARDS_FORCE_REGENERATE")
    force_regenerate = (
        force_override is not None
        and force_override.strip().lower() == "true"
    )
    if force_regenerate:
        LOGGER.warning(
            "Kényszerített napi újragenerálás aktív: a korábbi napi archívumot "
            "és SQLite-tartalékot nem állítom vissza, hogy ne éledjen fel a hibás draft."
        )
        write_outputs(
            archive_found=False,
            delivery_sent=False,
            sqlite_found=False,
            force_regenerate=True,
        )
        return False

    token = os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
    repository = os.getenv("GITHUB_REPOSITORY")
    branch = os.getenv("GITHUB_REF_NAME")
    current_run = os.getenv("GITHUB_RUN_ID")
    encryption_key = (
        os.getenv("WORLD_SHARDS_FALLBACK_ENCRYPTION_KEY")
        or os.getenv("SUPABASE_SECRET_KEY")
    )
    if not all((token, repository, branch, current_run)):
        LOGGER.warning("GitHub artifact-visszaállítás kihagyva: hiányzó Actions-környezet.")
        write_outputs(
            archive_found=False,
            delivery_sent=False,
            sqlite_found=False,
            force_regenerate=force_regenerate,
        )
        return False

    # The current-day archive is needed for email retries, while the newest
    # SQLite artifact may be from an earlier day and must survive until DB recovery.
    query = urlencode({"branch": branch, "per_page": 100})
    runs_url = (
        f"{API_ROOT}/repos/{repository}/actions/workflows/"
        f"world-shards-daily.yml/runs?{query}"
    )
    sqlite_restored = False
    archive_restored = False
    archive_processed = False
    delivery_sent = False

    try:
        runs = json.loads(api_get(runs_url, token))
        for run in runs.get("workflow_runs", []):
            if str(run.get("id")) == str(current_run):
                continue
            run_date = budapest_run_date(run.get("created_at") or "")
            artifacts_url = (
                f"{API_ROOT}/repos/{repository}/actions/runs/"
                f"{run['id']}/artifacts?per_page=100"
            )
            artifacts = json.loads(api_get(artifacts_url, token))
            candidates = [
                artifact for artifact in artifacts.get("artifacts", [])
                if artifact.get("name", "").startswith("world-shards-edition-")
                and not artifact.get("expired")
            ]

            for artifact in candidates:
                try:
                    archive_bytes = api_get(artifact["archive_download_url"], token)
                    with ZipFile(io.BytesIO(archive_bytes)) as bundle:
                        restore_quota_markers(bundle, run_date, today)
                        if not sqlite_restored:
                            sqlite_member = next(
                                (
                                    name for name in bundle.namelist()
                                    if Path(name).name == "world-shards-fallback.sqlite3.gpg"
                                ),
                                None,
                            )
                            if sqlite_member:
                                if not encryption_key:
                                    raise RuntimeError("Hiányzik az artifact visszafejtési kulcs.")
                                sqlite_bytes = decrypt_bytes(
                                    bundle.read(sqlite_member), encryption_key
                                )
                                if sqlite_bytes.startswith(b"SQLite format 3\x00"):
                                    sqlite_path = Path(os.getenv(
                                        "WORLD_SHARDS_SQLITE_PATH",
                                        "world-shards-fallback.sqlite3",
                                    ))
                                    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
                                    sqlite_path.write_bytes(sqlite_bytes)
                                    sqlite_restored = True
                                    LOGGER.info(
                                        "A korábbi SQLite tartalék-adattár visszaállítva a(z) %s futásból.",
                                        run["id"],
                                    )

                        if run_date == today and not force_regenerate and not archive_processed:
                            archive_member = next(
                                (
                                    name for name in bundle.namelist()
                                    if Path(name).name == f"edition-{today}.json.gpg"
                                ),
                                None,
                            )
                            if archive_member:
                                if not encryption_key:
                                    raise RuntimeError("Hiányzik az artifact visszafejtési kulcs.")
                                archive = json.loads(
                                    decrypt_bytes(bundle.read(archive_member), encryption_key)
                                )
                                edition = archive.get("edition") or {}
                                if (
                                    archive.get("archive_type") == "world_shards_edition"
                                    and archive.get("schema_version") == 1
                                    and edition.get("edition_date") == today
                                ):
                                    archive_dir = Path(
                                        os.getenv("WORLD_SHARDS_ARCHIVE_DIR", "world-shards-archive")
                                    )
                                    archive_dir.mkdir(parents=True, exist_ok=True)
                                    archive_path = archive_dir / f"edition-{today}.json"
                                    archive_path.write_text(
                                        json.dumps(archive, ensure_ascii=False, indent=2) + "\n",
                                        encoding="utf-8",
                                    )
                                    archive_processed = True
                                    archive_restored = edition.get("status") == "published"
                                    if not archive_restored:
                                        LOGGER.warning(
                                            "Mai archívum visszaállítva, de nincs Supabase-ban igazolt published státusza; "
                                            "helyreállítási példányként megmarad, nem blokkolhatja az újrapróbálkozást és e-mailt sem alapozhat meg."
                                        )

                                    receipt_member = next(
                                        (
                                            name for name in bundle.namelist()
                                            if Path(name).name == "delivery-receipt.json.gpg"
                                        ),
                                        None,
                                    )
                                    if receipt_member and archive_restored:
                                        receipt = json.loads(
                                            decrypt_bytes(bundle.read(receipt_member), encryption_key)
                                        )
                                        if (
                                            receipt.get("edition_date") == today
                                            and receipt.get("status") == "sent"
                                        ):
                                            (archive_dir / "delivery-receipt.json").write_text(
                                                json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8",
                                            )
                                            delivery_sent = True
                                    LOGGER.info(
                                        "Mai archívum visszaállítva a(z) %s futásból; kézbesítve=%s.",
                                        run["id"], delivery_sent,
                                    )
                except Exception:
                    LOGGER.exception(
                        "Korábbi archívum feldolgozása sikertelen (run=%s, artifact=%s).",
                        run.get("id"), artifact.get("name"),
                    )
                    continue

            if run_date < today and (sqlite_restored or archive_restored):
                break
            if sqlite_restored and archive_restored:
                break
    except Exception:
        LOGGER.exception("A korábbi WORLD SHARDS archívumok keresése sikertelen.")

    if force_regenerate:
        LOGGER.warning(
            "Kényszerített napi újragenerálás aktív: a korábbi napi kiadás-archívum "
            "és kézbesítési nyugta szándékosan nem kerül visszaállításra."
        )
    write_outputs(
        archive_found=archive_restored,
        delivery_sent=delivery_sent,
        sqlite_found=sqlite_restored,
        force_regenerate=force_regenerate,
    )
    return archive_restored

def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    restore_today_archive()


if __name__ == "__main__":
    main()
