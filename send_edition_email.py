"""Send a complete, verified WORLD SHARDS edition by email.

The validator preserves legacy archive counts and uses the date-specific 17-item
roster, including the three-day Captain / Monster Hunt / Team UP rotation.
"""
import base64
import hashlib
import hmac
import html
import json
import logging
import os
from pathlib import Path
import uuid
import smtplib
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

from resilient_storage import create_resilient_client
from edition_schedule import expected_counts as date_expected_counts
TIMEZONE = ZoneInfo("Europe/Budapest")
ROSTER_START_DATE = "2026-12-08"
LEGACY_expected_counts = {
    "research_frontier": 5,
    "art_of_the_day": 1,
    "the_thinker": 1,
    "battlefield": 1,
    "fundamentals": 1,
    "what_if": 1,
    "world_explorer": 3,
    "unsolved": 1,
    "music_of_the_day": 1,
    "monster_hunt": 1,
    "closing": 2,
    "vs": 1,
    "captain_bridge": 1,
}
def expected_counts_for_edition(edition):
    edition = edition or {}
    metadata = edition.get("metadata") or {}
    # Preserve the roster snapshot stored with historical editions. A later
    # manifest change must not invalidate an already published issue.
    snapshot = metadata.get("edition_manifest") if isinstance(metadata, dict) else None
    if isinstance(snapshot, dict) and isinstance(snapshot.get("counts"), dict):
        counts = dict(snapshot["counts"])
        counts["research_frontier"] = int(counts.get("research_frontier", 0)) + 2
        return counts
    edition_date = str(edition.get("edition_date") or "")
    if edition_date >= ROSTER_START_DATE:
        return date_expected_counts(edition_date)
    return dict(LEGACY_expected_counts)


def email_content_status(items, section_code=""):
    """Describe actual AGORA coverage instead of assuming both blocks exist."""
    if section_code:
        return "rovat-specifikus e-mail: %s" % section_code
    present = {
        item.get("editor_note")
        for item in items
        if item.get("section_code") == "research_frontier"
    }
    missing = [
        label for label in ("MAGYAR AGORA", "WORLD AGORA")
        if label not in present
    ]
    if missing:
        return "hiányzó AGORA-részek: %s" % ", ".join(missing)
    return "mindkét AGORA-rovat benne"


def expected_total_for_edition(edition):
    return sum(expected_counts_for_edition(edition).values())


SECTION_NAMES = {
    "research_frontier": "Kutatási határvidék",
    "art_of_the_day": "A nap műalkotása",
    "the_thinker": "A gondolkodó",
    "battlefield": "Csatatér",
    "fundamentals": "Alapok",
    "what_if": "WHAT IF – Mi lett volna, ha?",
    "world_explorer": "Világjáró",
    "unsolved": "Megoldatlan rejtély",
    "music_of_the_day": "A nap zenéje",
    "monster_hunt": "Napi szörnyvadászat",
    "closing": "Lezárás",
    "vs": "VS. – Két karakter összecsapása",
    "captain_bridge": "Kapitány a hídon",
    "language_of_the_day": "Language of the Day",
    "cisa_daily_challenge": "CISA Daily Challenge",
    "editorial_oracle": "Szerkesztői jósda",
    "team_up": "Team UP – csapatépítő küldetés",
}
MAGAZINE_URL = "https://jayb951.github.io/Synapse/"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("world-shards-email")


def get_supabase_client():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    return create_resilient_client(url, key)

def validate_edition(edition, items, require_published=True):
    expected_counts = expected_counts_for_edition(edition)
    expected_total = sum(expected_counts.values())
    if not edition or (require_published and edition.get("status") != "published"):
        raise RuntimeError("Az e-mail nem küldhető: a napi kiadás nem published státuszú.")
    metadata = edition.get("metadata") if isinstance(edition.get("metadata"), dict) else {}
    partial = metadata.get("publication_mode") == "partial"
    if partial:
        if not 1 <= len(items) < expected_total:
            raise RuntimeError(f"Az e-mail nem küldhető: érvénytelen részleges elemszám ({len(items)}/{expected_total}).")
        positions = [item.get("position") for item in items]
        if len(positions) != len(set(positions)) or any(not isinstance(p, int) or p < 1 or p > expected_total for p in positions):
            raise RuntimeError("Az e-mail nem küldhető: hibás vagy ismétlődő pozíció a részleges kiadásban.")
    else:
        if len(items) != expected_total:
            raise RuntimeError(f"Az e-mail nem küldhető: {len(items)}/{expected_total} elem található.")
        counts = Counter(item.get("section_code") for item in items)
        if dict(counts) != expected_counts:
            raise RuntimeError(f"Az e-mail nem küldhető: hibás rovateloszlás: {dict(counts)}.")
        positions = [item.get("position") for item in items]
        if sorted(positions) != list(range(1, expected_total + 1)):
            raise RuntimeError(f"Az e-mail nem küldhető: a pozíciók nem folytonosak 1–{expected_total} között.")
    for item in items:
        if (
            item.get("processing_status") != "completed"
            or not item.get("display_title")
            or not item.get("display_summary")
            or not item.get("display_body")
        ):
            raise RuntimeError(
                f"Az e-mail nem küldhető: hiányos feldolgozás a(z) {item.get('position')}. elemnél."
            )


def safe_source_url(value):
    if not value:
        return None
    parsed = urlparse(str(value))
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return str(value)


def get_image_details(source):
    """Return a safe externally hosted image URL and a useful alt description."""
    metadata = source.get("metadata") or {}
    candidates = [
        source.get("image_url"),
        metadata.get("image_url"),
        metadata.get("artwork_url"),
    ]
    image_url = next(
        (safe_source_url(value) for value in candidates if safe_source_url(value)),
        None,
    )
    alt_text = (
        metadata.get("alt_text")
        or metadata.get("alt")
        or metadata.get("comic_title")
        or source.get("source_name")
        or "A cikkhez tartozó kép"
    )
    return image_url, str(alt_text)


def build_exoplanet_illustration_html():
    """Email-safe schematic fallback matching the web edition's CSS planet artwork."""
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="margin:14px 0 18px;border-collapse:collapse;background-color:#0b1423;">'
        '<tr><td align="center" valign="middle" height="250" '
        'style="height:250px;padding:20px 12px;text-align:center;background-color:#0b1423;">'
        '<div style="width:144px;height:144px;margin:12px auto 18px;border-radius:50%;'
        'background-color:#8b5d58;'
        'background-image:radial-gradient(circle at 32% 28%,#d9b78c 0,#a66c55 23%,'
        '#5e3d56 55%,#172b45 78%);'
        'box-shadow:0 0 38px rgba(110,145,185,.3),inset -18px -14px 28px rgba(0,0,0,.55);">'
        '&nbsp;</div>'
        '<div style="color:#91a0b2;font-family:Arial,sans-serif;font-size:10px;'
        'letter-spacing:2px;text-align:center;">SEMATIKUS ILLUSZTRÁCIÓ</div>'
        '<div style="color:#91a0b2;font-family:Arial,sans-serif;font-size:10px;'
        'margin-top:5px;text-align:center;">Nem tényleges bolygófelvétel</div>'
        '</td></tr></table>'
    )


def build_rating_links(items, supabase_url, signing_secret, voter_token, now=None):
    """Create signed, expiring links; opening a link never writes a rating."""
    if not supabase_url or not signing_secret or len(signing_secret) < 32:
        raise ValueError("Érvénytelen értékelési URL vagy túl rövid aláírókulcs.")
    voter_token = str(uuid.UUID(voter_token))
    now = now or datetime.now(timezone.utc)
    expires = int((now + timedelta(days=30)).timestamp())
    endpoint = supabase_url.rstrip("/") + "/functions/v1/email-rating"
    links = {}
    for item in items:
        item_id = str(uuid.UUID(item["id"]))
        item_links = {}
        for rating in range(1, 6):
            message = f"{item_id}|{rating}|{voter_token}|{expires}".encode("utf-8")
            signature = base64.urlsafe_b64encode(
                hmac.new(signing_secret.encode("utf-8"), message, hashlib.sha256).digest()
            ).decode("ascii").rstrip("=")
            query = urlencode({
                "item_id": item_id,
                "rating": rating,
                "voter_token": voter_token,
                "exp": expires,
                "sig": signature,
            })
            item_links[rating] = f"{endpoint}?{query}"
        links[item_id] = item_links
    return links


def build_email_bodies(edition, items, source_by_id, rating_links_by_item=None):
    expected_total = expected_total_for_edition(edition)
    date_label = datetime.strptime(edition["edition_date"], "%Y-%m-%d").strftime("%Y. %m. %d.")
    section_code = os.getenv("EMAIL_SECTION_CODE", "").strip()
    plain = [
        f"WORLD SHARDS – {date_label}",
        edition.get("introduction") or "A napi WORLD SHARDS kiadása.",
        "",
        (
            f"MANUÁLISAN HELYREÁLLÍTOTT ROVAT: {('AGORA' if section_code == 'agora' else SECTION_NAMES.get(section_code, section_code))}."
            if section_code
            else (
                f"FIGYELEM: automatikusan publikált részleges kiadás: "
                f"{len(items)}/{expected_total} elkészült tartalom. A hiányzó rovatok nem készültek el."
                if (edition.get("metadata") or {}).get("publication_mode") == "partial"
                else f"A kiadás mind a {expected_total} tartalma, rovatonként rendezve:"
            )
        ),
        "",
    ]
    html_sections = []
    current_section = None

    def email_order_key(row):
        section_code = row.get("section_code")
        editor_note = row.get("editor_note")
        if section_code == "research_frontier" and editor_note == "MAGYAR AGORA":
            return (0, 0)
        if section_code == "research_frontier" and editor_note == "WORLD AGORA":
            return (0, 1)
        return (1, row.get("position", 0))

    # Keep the email's opening consistent even for editions created before
    # the builder's AGORA-first ordering was introduced.
    for item in sorted(items, key=email_order_key):
        section_code = item["section_code"]
        section_title = SECTION_NAMES.get(section_code, section_code)
        if section_code == "research_frontier":
            editor_note = item.get("editor_note")
            if editor_note == "MAGYAR AGORA":
                section_title = "Magyar AGORA"
            elif editor_note == "WORLD AGORA":
                section_title = "WORLD AGORA"
        if section_title != current_section:
            current_section = section_title
            plain.extend(["", "=" * 58, section_title.upper(), "=" * 58, ""])
            html_sections.append(
                f'<h2 style="margin:30px 0 14px;padding-bottom:8px;'
                f'border-bottom:2px solid #c8a96a;color:#243044;">{html.escape(section_title)}</h2>'
            )

        title = item["display_title"]
        summary = item["display_summary"]
        body = item["display_body"]
        source = source_by_id.get(item.get("content_item_id"), {})
        source_name = source.get("source_name") or ""
        source_url = safe_source_url(source.get("source_url"))
        image_url, image_alt = get_image_details(source)
        is_exoplanet = (
            section_code == "world_explorer"
            and (source.get("metadata") or {}).get("world_explorer_type") == "exoplanet"
        )

        agora_note = item.get("editor_note") if section_code == "research_frontier" else None
        source_metadata = source.get("metadata") if isinstance(source.get("metadata"), dict) else {}
        agora_figures_plain = []
        agora_figures_html = ""
        if agora_note in ("MAGYAR AGORA", "WORLD AGORA") and source_metadata.get("historical_figures"):
            news = (source_metadata.get("news_items") or [{}])[0]
            title = news.get("title") or title
            article_summaries = news.get("article_summaries") or []
            if article_summaries and article_summaries[0].get("summary"):
                summary = article_summaries[0]["summary"]
            source_refs = source_metadata.get("source_references") or []
            if source_refs:
                source_name = source_refs[0].get("publisher") or source_name
                source_url = safe_source_url(source_refs[0].get("url")) or source_url
            figure_html_parts = []
            for figure in source_metadata.get("historical_figures") or []:
                name = str(figure.get("name") or "Történelmi megszólaló")
                role = str(figure.get("role") or "")
                lifespan = str(figure.get("lifespan") or "")
                position = str(figure.get("position") or "")
                question = str(figure.get("provocative_question") or "")
                portrait_url = safe_source_url(figure.get("image_url"))
                agora_figures_plain.extend([name, role, lifespan, position])
                if question:
                    agora_figures_plain.append("Kérdés: " + question)
                if portrait_url:
                    agora_figures_plain.append("Portré: " + portrait_url)
                portrait_html = (
                    f'<img src="{html.escape(portrait_url, quote=True)}" '
                    f'alt="{html.escape(name, quote=True)}" '
                    'width="76" height="76" style="display:block;width:76px;height:76px;'
                    'object-fit:cover;border-radius:50%;" />'
                    if portrait_url else ""
                )
                figure_html_parts.append(
                    '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                    'style="margin:14px 0;border-collapse:collapse;"><tr>'
                    '<td width="88" valign="top" style="padding:0 12px 0 0;">'
                    + portrait_html
                    + '</td><td valign="top" style="font-size:14px;line-height:1.6;">'
                    + f'<div style="font-weight:bold;color:#243044;">{html.escape(name)}</div>'
                    + f'<div style="font-size:12px;color:#777;margin-bottom:2px;">{html.escape(role)}</div>'
                    + (f'<div style="font-size:12px;color:#777;margin-bottom:6px;">{html.escape(lifespan)}</div>' if lifespan else "")
                    + f'<div style="white-space:pre-line;">{html.escape(position)}</div>'
                    + (f'<div style="margin-top:7px;font-style:italic;color:#6e572b;">Kérdés: {html.escape(question)}</div>' if question else "")
                    + '</td></tr></table>'
                )
            agora_figures_html = "".join(figure_html_parts)
            body_parts = []
            if source_metadata.get("agora_verdict"):
                body_parts.extend(["VITA", source_metadata["agora_verdict"]])
            if len(source_refs) > 1:
                body_parts.append("További megerősítő források")
                body_parts.extend(
                    f"{entry.get('publisher') or 'Forrás'}: {entry.get('url')}"
                    for entry in source_refs[1:] if safe_source_url(entry.get("url"))
                )
            body = "\n\n".join(str(part).strip() for part in body_parts if str(part or "").strip())

        monster_table_html = ""
        monster_table_plain = []
        if section_code == "monster_hunt":
            game = source_metadata.get("monster_hunt") or {}
            classes = game.get("classes") or {}
            winners = game.get("winners") or {}
            game_parts = [
                "JÁTÉK MENETE",
                "Válassz Harcost, Mágust vagy Tolvajt, majd dobj egy valódi hatoldalú kockával. "
                "A dobás eredményét a weboldalon rögzítheted; a játék logikája a betöltés után offline működik.",
                "A kasztok hat állandó támadása táblázatban:",
            ]
            table_rows = []
            for class_key in ("warrior", "mage", "thief"):
                class_data = classes.get(class_key) or {}
                class_name = class_data.get("name") or class_key
                for attack in class_data.get("attacks") or []:
                    attack_name = str(attack.get("name") or "Támadás")
                    description = str(attack.get("description") or "")
                    table_rows.append((class_name, attack_name, description))
            monster_table_plain = [
                "KASZT | TÁMADÁS | LEÍRÁS",
                *[f"{class_name} | {attack_name} | {description}"
                  for class_name, attack_name, description in table_rows],
                "",
            ]
            row_html = "".join(
                '<tr>'
                f'<td style="padding:7px 8px;border-bottom:1px solid #e6e1d8;vertical-align:top;">{html.escape(class_name)}</td>'
                f'<th scope="row" style="padding:7px 8px;border-bottom:1px solid #e6e1d8;text-align:left;vertical-align:top;">{html.escape(attack_name)}</th>'
                f'<td style="padding:7px 8px;border-bottom:1px solid #e6e1d8;vertical-align:top;color:#555;">{html.escape(description)}</td>'
                '</tr>'
                for class_name, attack_name, description in table_rows
            )
            monster_table_html = (
                '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                'style="margin:12px 0 20px;border-collapse:collapse;font-size:12px;line-height:1.45;">'
                '<thead><tr style="background:#f4f1ea;">'
                '<th style="padding:8px;text-align:left;">Kaszt</th>'
                '<th style="padding:8px;text-align:left;">Támadás</th>'
                '<th style="padding:8px;text-align:left;">Leírás</th>'
                '</tr></thead><tbody>' + row_html + '</tbody></table>'
            )
            game_parts.append("A MAI NYERŐ TÁMADÁSOK ÉS DOBÁSÉRTÉKEK")
            for class_key in ("warrior", "mage", "thief"):
                class_data = classes.get(class_key) or {}
                winner = winners.get(class_key) or {}
                attack = next(
                    (entry for entry in class_data.get("attacks") or []
                     if entry.get("id") == winner.get("attack_id")),
                    {},
                )
                game_parts.append(
                    str(class_data.get("name") or class_key)
                    + ": " + str(winner.get("roll") or "?")
                    + " – " + str(attack.get("name") or "ismeretlen támadás")
                )
            body = body + "\n\n" + "\n\n".join(game_parts)

        plain.extend([title, "-" * min(len(title), 50), summary, ""])
        if source_name or source_url:
            source_line = "Elsődleges hírforrás: " + source_name
            if source_url:
                source_line += (" – " if source_name else "") + source_url
            plain.extend([source_line, ""])
        if is_exoplanet:
            plain.extend(["SEMATIKUS ILLUSZTRÁCIÓ – nem tényleges bolygófelvétel.", ""])
        elif image_url:
            plain.extend([f"Kép: {image_url}", ""])
        if agora_figures_plain:
            plain.extend(agora_figures_plain + [""])
        if monster_table_plain:
            plain.extend(monster_table_plain)
        plain.extend([body, ""])

        body_paragraphs = "".join(
            f'<p style="margin:0 0 14px;line-height:1.65;white-space:pre-line;">{html.escape(part)}</p>'
            for part in body.split("\n\n") if part.strip()
        )
        source_html = ""
        if source_name or source_url:
            source_html = '<p style="font-size:12px;color:#666;margin-top:12px;">Forrás: '
            if source_url:
                source_html += f'<a href="{html.escape(source_url, quote=True)}">{html.escape(source_name or source_url)}</a>'
            else:
                source_html += html.escape(source_name)
            source_html += "</p>"

        rating_html = ""
        rating_links = {} if agora_note in ("MAGYAR AGORA", "WORLD AGORA") else (rating_links_by_item or {}).get(item.get("id"), {})
        if rating_links:
            stars = " ".join(
                f'<a href="{html.escape(rating_links[score], quote=True)}" '
                f'style="color:#b18a42;text-decoration:none;font-size:23px;letter-spacing:2px;" '
                f'aria-label="{score} csillag">★</a>'
                for score in range(1, 6)
            )
            rating_html = (
                '<div style="margin-top:18px;padding:12px 14px;background:#f7f5f0;'
                'border-left:3px solid #c8a96a;">'
                '<div style="font-size:12px;color:#555;margin-bottom:5px;">Értékeld ezt a cikket:</div>'
                f'<div>{stars}</div>'
                '<div style="font-size:10px;color:#777;margin-top:4px;">'
                'A választás a megnyíló oldalon külön megerősítést igényel.</div></div>'
            )
            plain.extend(["Értékeld a cikket (a link megnyitása után erősítsd meg):"])
            plain.extend([f"{score} csillag: {rating_links[score]}" for score in range(1, 6)])
            plain.append("")

        image_html = ""
        if is_exoplanet:
            image_html = build_exoplanet_illustration_html()
        elif image_url:
            image_html = (
                '<div style="margin:14px 0 18px;text-align:center;">'
                f'<img src="{html.escape(image_url, quote=True)}" '
                f'alt="{html.escape(image_alt, quote=True)}" '
                'style="display:block;width:100%;max-width:680px;height:auto;'
                'margin:0 auto;border-radius:6px;" />'
                '</div>'
            )

        html_sections.append(
            '<article style="margin:0 0 26px;padding:0 0 18px;border-bottom:1px solid #e6e1d8;">'
            f'<h3 style="margin:0 0 8px;color:#182538;font-size:19px;">{html.escape(title)}</h3>'
            f'<p style="margin:0 0 14px;color:#555;font-style:italic;line-height:1.5;">{html.escape(summary)}</p>'
            f'{image_html}{agora_figures_html}{monster_table_html}{source_html}{body_paragraphs}{rating_html}</article>'
        )

        agora_note = item.get("editor_note") if section_code == "research_frontier" else None
        if agora_note in ("MAGYAR AGORA", "WORLD AGORA"):
            anchor = "agora-hungary" if agora_note == "MAGYAR AGORA" else "agora-world"
            vote_url = f"{MAGAZINE_URL}?edition={edition['edition_date']}#{anchor}"
            html_sections.append(
                '<div style="margin:-12px 0 28px;padding:14px 16px;background:#f7f5f0;'
                'border:1px solid #e6e1d8;border-radius:5px;">'
                '<div style="font-size:11px;font-weight:bold;letter-spacing:1px;color:#6e572b;margin-bottom:8px;">'
                'VITA · SZAVAZZ A WEBOLDALON</div>'
                '<div style="display:flex;height:9px;overflow:hidden;border-radius:8px;background:#e4dfd5;">'
                '<span style="display:block;width:50%;background:#c5a66b;"></span>'
                '<span style="display:block;width:50%;background:#8294a8;"></span></div>'
                '<div style="display:flex;justify-content:space-between;font-size:10px;color:#666;margin:5px 0 10px;">'
                '<span>50% · 50%</span><span>Az eredmény még nyitott</span></div>'
                f'<a href="{html.escape(vote_url, quote=True)}" style="color:#6e572b;font-size:12px;font-weight:bold;">'
                'Szavazás és élő eredmény megtekintése ↗</a></div>'
            )
            plain.extend([
                "VITA – SZAVAZZ A WEBOLDALON (az e-mailben látható 50–50 csak semleges grafika):",
                "50% – 50% · Az eredmény még nyitott.",
                vote_url,
                "",
            ])

    plain.extend([
        "",
        "-" * 58,
        "A teljes online magazin:",
        MAGAZINE_URL,
        "",
        "Automatikus levél – a kiadás sikeres publikálása után küldve.",
    ])
    html_body = f"""<!doctype html>
<html lang="hu"><head><meta charset="utf-8"></head>
<body style="margin:0;background:#f4f2ed;font-family:Arial,Helvetica,sans-serif;color:#273142;">
<div style="max-width:760px;margin:0 auto;padding:28px 20px;background:#ffffff;">
<header style="padding:10px 0 24px;border-bottom:4px solid #c8a96a;">
<div style="font-size:12px;letter-spacing:3px;color:#8a744d;">NAPI DIGITÁLIS MAGAZIN</div>
<h1 style="margin:8px 0;color:#182538;font-family:Georgia,serif;">WORLD SHARDS</h1>
<p style="margin:0;color:#666;">{html.escape(date_label)} · {"Részleges napi kiadás" if (edition.get("metadata") or {}).get("publication_mode") == "partial" else "Teljes napi kiadás"}</p>
</header>
<p style="line-height:1.6;">{html.escape(edition.get("introduction") or "A világ legérdekesebb felfedezései egyetlen kiadásban.")}</p>
<p style="color:#666;font-size:13px;">{len(items)}/{expected_total} szerkesztett tartalom · {"A hiányzó rovatokat a következő napon újrapróbáljuk." if (edition.get("metadata") or {}).get("publication_mode") == "partial" else "Magyar és nemzetközi AGORA-val."}</p>
{''.join(html_sections)}
<footer style="margin-top:30px;padding-top:18px;border-top:2px solid #c8a96a;">
<a href="{MAGAZINE_URL}" style="color:#6e572b;">WORLD SHARDS – online magazin</a>
<p style="font-size:11px;color:#777;">Automatikus levél, sikeres publikálás után küldve.</p>
</footer></div></body></html>"""
    return "\n".join(plain), html_body, date_label


def load_local_archive():
    """Load a previously validated, complete edition without requiring Supabase."""
    target_date = os.getenv("EDITION_DATE") or datetime.now(TIMEZONE).date().isoformat()
    configured_path = os.getenv("WORLD_SHARDS_ARCHIVE_PATH")
    archive_path = (
        Path(configured_path) if configured_path
        else Path(os.getenv("WORLD_SHARDS_ARCHIVE_DIR", "world-shards-archive"))
        / f"edition-{target_date}.json"
    )
    if not archive_path.is_file():
        return None
    archive = json.loads(archive_path.read_text(encoding="utf-8"))
    if archive.get("archive_type") != "world_shards_edition" or archive.get("schema_version") != 1:
        raise RuntimeError(f"Ismeretlen vagy hibás WORLD SHARDS archívum: {archive_path}")
    edition = archive.get("edition") or {}
    items = archive.get("items") or []
    source_by_id = archive.get("source_by_id") or {}
    if edition.get("edition_date") != target_date:
        raise RuntimeError("A helyi archívum dátuma nem egyezik a mai budapesti dátummal.")
    # A local archive is deliverable only when it records a Supabase-verified publication.
    validate_edition(edition, items, require_published=True)
    logger.info("A Supabase-ban publikált napi kiadás helyi archívumból töltve: %s", archive_path)
    return edition, items, source_by_id


def load_published_edition(supabase):
    edition_date = os.getenv("EDITION_DATE") or datetime.now(TIMEZONE).date().isoformat()
    section_recovery = bool(os.getenv("EMAIL_SECTION_CODE", "").strip())
    edition_query = (
        supabase.table("shard_editions")
        .select("id,edition_date,title,introduction,status,metadata")
        .eq("edition_date", edition_date)
    )
    if section_recovery:
        edition_query = edition_query.in_("status", ["draft", "published"])
    else:
        edition_query = edition_query.eq("status", "published")
    edition_response = edition_query.limit(1).execute()
    if not edition_response.data:
        raise RuntimeError(f"Nincs ma ({edition_date}) published kiadás; e-mail nem küldhető.")
    edition = edition_response.data[0]

    items_response = (
        supabase.table("shard_edition_items")
        .select(
            "id,content_item_id,section_code,position,editor_note,processing_status,"
            "display_title,display_summary,display_body"
        )
        .eq("edition_id", edition["id"])
        .order("position")
        .execute()
    )
    items = items_response.data or []
    if (edition.get("metadata") or {}).get("publication_mode") == "partial":
        items = [item for item in items if item.get("processing_status") == "completed"]
    validate_edition(edition, items, require_published=not section_recovery)

    content_ids = list(dict.fromkeys(item["content_item_id"] for item in items if item.get("content_item_id")))
    source_by_id = {}
    if content_ids:
        source_response = (
            supabase.table("shard_content_items")
            .select("id,source_name,source_url,image_url,metadata")
            .in_("id", content_ids)
            .execute()
        )
        source_by_id = {row["id"]: row for row in (source_response.data or [])}

    return edition, items, source_by_id


def send_email(plain_body, html_body, date_label, edition=None):
    sender = os.getenv("MAIL_USERNAME")
    password = os.getenv("MAIL_PASSWORD")
    recipient = os.getenv("NOTIFY_EMAIL")
    if not sender or not password or not recipient:
        raise RuntimeError(
            "E-mail nem küldhető: hiányzik a MAIL_USERNAME, MAIL_PASSWORD vagy WORLD_SHARDS_NOTIFY_EMAIL secret."
        )

    message = EmailMessage()
    section_code = os.getenv("EMAIL_SECTION_CODE", "").strip()
    if section_code:
        section_label = "AGORA" if section_code == "agora" else SECTION_NAMES.get(section_code, section_code)
        message["Subject"] = f"WORLD SHARDS – rovat-helyreállítás: {section_label} ({date_label})"
    else:
        message["Subject"] = f"WORLD SHARDS – {'részleges' if ((edition or {}).get('metadata') or {}).get('publication_mode') == 'partial' else 'teljes'} napi kiadás ({date_label})"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(plain_body)
    message.add_alternative(html_body, subtype="html")

    for attempt in range(1, 4):
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
                smtp.login(sender, password)
                smtp.send_message(message)
            logger.info("A napi kiadás e-mailben elküldve: %s", recipient)
            return True
        except smtplib.SMTPResponseException as exc:
            transient = 400 <= int(getattr(exc, "smtp_code", 0)) < 500
            if not transient or attempt == 3:
                raise
            logger.warning(
                "Átmeneti SMTP-válaszhiba (%s); újrapróbálkozás %s/3.",
                getattr(exc, "smtp_code", "ismeretlen"), attempt + 1,
            )
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, TimeoutError, OSError):
            if attempt == 3:
                raise
            logger.exception("Átmeneti SMTP-kapcsolati hiba; újrapróbálkozás %s/3.", attempt + 1)
        time.sleep(20 * attempt)

    return False

def save_delivery_receipt(edition):
    """Persist a receipt beside the edition so later scheduled runs do not resend it."""
    archive_dir = Path(os.getenv("WORLD_SHARDS_ARCHIVE_DIR", "world-shards-archive"))
    archive_dir.mkdir(parents=True, exist_ok=True)
    receipt = {
        "edition_date": edition["edition_date"],
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "status": "sent",
    }
    receipt_path = archive_dir / "delivery-receipt.json"
    temporary_path = receipt_path.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(receipt_path)
    logger.info("A kézbesítési nyugta elmentve: %s", receipt_path)


def main():
    section_code = os.getenv("EMAIL_SECTION_CODE", "").strip()
    archived = None
    if not section_code:
        try:
            archived = load_local_archive()
        except RuntimeError as error:
            # Older or failed-publication archives may be drafts. Fall back to a
            # fresh Supabase published-status read; never deliver the draft copy.
            logger.warning(
                "A helyi archívum nem igazolt published kiadás; Supabase-visszaellenőrzés következik: %s",
                error,
            )
    if archived:
        edition, items, source_by_id = archived
    else:
        supabase = get_supabase_client()
        edition, items, source_by_id = load_published_edition(supabase)

    if section_code:
        if section_code == "agora":
            items = [
                item for item in items
                if item.get("editor_note") in {"MAGYAR AGORA", "WORLD AGORA"}
            ]
            if len(items) != 2:
                raise RuntimeError("Az AGORA külön e-mailje csak mindkét AGORA-rész elkészülte után küldhető.")
        elif section_code == "research_frontier":
            items = [
                item for item in items
                if item.get("section_code") == "research_frontier"
                and item.get("editor_note") not in {"MAGYAR AGORA", "WORLD AGORA"}
            ]
        else:
            items = [item for item in items if item.get("section_code") == section_code]
        if not items:
            raise RuntimeError(f"A(z) {section_code} rovat külön e-mailje nem küldhető: nincs kész tartalom.")

    rating_links = None
    rating_secret = os.getenv("EMAIL_RATING_SECRET")
    rating_voter_token = os.getenv("EMAIL_RATING_VOTER_TOKEN")
    if rating_secret and rating_voter_token:
        try:
            rating_links = build_rating_links(
                items,
                os.getenv("SUPABASE_URL", ""),
                rating_secret,
                rating_voter_token,
            )
            logger.info("Az e-mailhez 1–5 csillagos értékelési linkek készültek.")
        except Exception:
            logger.exception(
                "Az opcionális értékelési linkek nem készültek el; "
                "a teljes magazin e-mail ettől függetlenül elküldhető."
            )
    else:
        logger.info("Az e-mail értékelési linkek nélkül készül.")

    plain_body, html_body, date_label = build_email_bodies(
        edition, items, source_by_id, rating_links
    )
    logger.info("E-mail tartalma ellenőrizve: %s elem; %s.", len(items), email_content_status(items, section_code))
    if not send_email(plain_body, html_body, date_label, edition=edition):
        raise RuntimeError("Az SMTP-küldés nem igazolható; a napi workflow hibával álljon le.")
    if not section_code:
        save_delivery_receipt(edition)
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("delivery_sent=true\n")

if __name__ == "__main__":
    main()
