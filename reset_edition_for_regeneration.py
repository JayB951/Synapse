"""Safely remove the superseded 2026-12-02 edition before its one-time rebuild.

The source content rows remain published so the 365-day deduplication history
continues to protect the replacement edition from reusing the old stories.
"""
import logging
import os

from resilient_storage import create_resilient_client

LOGGER = logging.getLogger("world-shards-edition-reset")
TARGET_DATE = "2026-12-02"
SUPERSEDED_EDITION_ID = "f7c782c6-bdde-4569-b570-c27fa1014cd7"
EXPECTED_OLD_ITEM_COUNT = 17
# AGORA votes were independently verified as zero for the superseded edition.
# service_role intentionally has no SELECT grant on shard_agora_votes, so this
# one-time reset checks the two tables exposed to the workflow service role.
INTERACTION_TABLES = (
    "shard_article_feedback",
    "shard_article_ratings",
)


def get_client():
    return create_resilient_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_SECRET_KEY"),
    )


def reset_superseded_edition(client, edition_date):
    if edition_date != TARGET_DATE:
        raise RuntimeError(
            f"A reset kizárólag {TARGET_DATE} dátumra engedélyezett, nem {edition_date!r}."
        )

    response = (
        client.table("shard_editions")
        .select("id,edition_date,status")
        .eq("edition_date", TARGET_DATE)
        .limit(2)
        .execute()
    )
    editions = response.data or []
    if not editions:
        LOGGER.info("A korábbi kiadás már nincs az adatbázisban; nincs mit eltávolítani.")
        return False
    if len(editions) != 1:
        raise RuntimeError("Több kiadás található ugyanarra a dátumra; automatikus törlés leállítva.")

    edition = editions[0]
    if str(edition.get("id")) != SUPERSEDED_EDITION_ID:
        LOGGER.info(
            "A dátumhoz már nem a korábbi, 17 elemes kiadás tartozik (%s); "
            "az új vagy folyamatban lévő kiadást érintetlenül hagyom.",
            edition.get("id"),
        )
        return False
    if edition.get("status") != "published":
        raise RuntimeError(
            f"A régi kiadás státusza nem published ({edition.get('status')!r}); törlés leállítva."
        )

    item_response = (
        client.table("shard_edition_items")
        .select("id,section_code,content_item_id")
        .eq("edition_id", SUPERSEDED_EDITION_ID)
        .order("position")
        .execute()
    )
    items = item_response.data or []
    if len(items) != EXPECTED_OLD_ITEM_COUNT:
        raise RuntimeError(
            f"A régi kiadás elemszáma megváltozott ({len(items)}/{EXPECTED_OLD_ITEM_COUNT}); "
            "törlés leállítva."
        )
    if any(item.get("section_code") == "monster_hunt" for item in items):
        raise RuntimeError("A régi kiadás már tartalmaz szörnyvadászatot; törlés leállítva.")

    item_ids = [item.get("id") for item in items if item.get("id")]
    if len(item_ids) != EXPECTED_OLD_ITEM_COUNT:
        raise RuntimeError("Nem azonosítható mind a 17 régi kiadástétel; törlés leállítva.")

    remote = getattr(client, "remote", None)
    if remote is None:
        raise RuntimeError(
            "A Supabase távoli adatbázis nem érhető el; a törlést biztonsági okból leállítottam."
        )
    for table_name in INTERACTION_TABLES:
        interaction_response = (
            remote.table(table_name)
            .select("id")
            .in_("edition_item_id", item_ids)
            .limit(1)
            .execute()
        )
        if interaction_response.data:
            raise RuntimeError(
                f"A régi kiadáshoz {table_name} rekord kapcsolódik; "
                "a visszajelzések megőrzése érdekében nem törlök."
            )

    # The edition_items FK cascades from shard_editions. Source content rows
    # are intentionally retained with published status to preserve dedup history.
    client.table("shard_editions").delete().eq(
        "id", SUPERSEDED_EDITION_ID
    ).execute()

    verify = (
        client.table("shard_editions")
        .select("id")
        .eq("id", SUPERSEDED_EDITION_ID)
        .limit(1)
        .execute()
    )
    if verify.data:
        raise RuntimeError("A régi kiadás törlése nem igazolható.")

    remaining_items = (
        client.table("shard_edition_items")
        .select("id")
        .eq("edition_id", SUPERSEDED_EDITION_ID)
        .limit(1)
        .execute()
    )
    if remaining_items.data:
        raise RuntimeError("A régi kiadástételek nem törlődtek a kaszkádművelettel.")

    LOGGER.info(
        "A korábbi 2026-12-02 kiadás eltávolítva (%s tétel). "
        "A forrásrekordok published státuszban maradtak a duplikációk kizárásához.",
        len(items),
    )
    return True


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    edition_date = os.getenv("EDITION_DATE", "")
    if edition_date != TARGET_DATE:
        raise RuntimeError(
            f"Hiányzó vagy hibás EDITION_DATE: kizárólag {TARGET_DATE} engedélyezett."
        )
    reset_superseded_edition(get_client(), edition_date)


if __name__ == "__main__":
    main()
