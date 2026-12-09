# WORLD SHARDS – csillagos értékelés telepítése

> **Állapot 2026-12-09:** ez egyszeri telepítési runbook, nem napi működési utasítás. A production audit szerint az email-rating Edge Function v5 ACTIVE, és a forrása egyezik a repository verzióval. A teljes projekt normatív követelményeit a gyökérben lévő WORLD_SHARDS_CURRENT_SPEC.md tartalmazza. Meglévő production telepítésnél ne futtasd újra a SQL-t, és ne telepítsd újra az Edge Functiont pusztán e dokumentum alapján.

A webes felület már az új `shard_article_ratings` táblát használja. Új környezetben az e-mailes értékeléshez az Edge Function és a két titok beállítása is szükséges. A régi `shard_article_feedback` tábla változatlan marad.

## 1. Adatbázis

1. Nyisd meg a Supabase projekt SQL Editorát.
2. Másold be és futtasd a `supabase/shard_article_ratings.sql` teljes tartalmát.
3. Ellenőrizd, hogy létrejött a `shard_article_ratings` tábla és a `get_article_rating_summaries(uuid[])` függvény.

## 2. Edge Function

Új, még nem telepített Supabase projektben hozz létre egy `email-rating` nevű Edge Functiont, és a teljes `supabase/functions/email-rating/index.ts` tartalmat használd. A meglévő production példány v5-ös verziója már aktív.

A függvény nyilvános GET kérést fogad, de az csak a megerősítő oldalt jeleníti meg. Az adatbázisba kizárólag a külön POST megerősítés ír.

A függvény JWT-ellenőrzését ki kell kapcsolni, mert az e-mailből érkező olvasó nem rendelkezik Supabase bejelentkezési tokennel. A repó `supabase/config.toml` fájlja CLI-s telepítésnél ezt már beállítja (`verify_jwt = false`).

A Supabase Edge Function környezetében legyen elérhető:
- `SUPABASE_URL` (Supabase által biztosított)
- `SUPABASE_SERVICE_ROLE_KEY` (Supabase által biztosított, titkos marad)
- `EMAIL_RATING_SECRET` (általad beállított, legalább 32 karakteres titok)

## 3. GitHub Actions titkok

A GitHub repóban: Settings → Secrets and variables → Actions → New repository secret.

Hozd létre:
- `EMAIL_RATING_SECRET`: ugyanaz a titok, mint amit a Supabase Edge Function titkai közé felvettél.
- `EMAIL_RATING_VOTER_TOKEN`: egy általad generált UUID, például PowerShellben: `[guid]::NewGuid().ToString()`. Ezt egyszer kell létrehozni, és később változatlanul kell hagyni.

A meglévő `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `MAIL_USERNAME`, `MAIL_PASSWORD` és `WORLD_SHARDS_NOTIFY_EMAIL` titkok továbbra is szükségesek.

**A titkokat ne küldd el chatben, és ne tedd be a GitHub-kódba.**

## 4. Működés ellenőrzése

- A GitHub Actions `WORLD SHARDS – Rating Tests` workflow automatikusan ellenőrzi a Python e-mailteszteket és a frontend JavaScript szintaxisát.
- Új környezetben az első tényleges e-mailküldés előtt ellenőrizd, hogy az SQL és az Edge Function telepítése kész, és a két új GitHub Actions secret is be van állítva. A meglévő production környezetben a 2026-12-09-i audit már igazolta az aktív Edge Functiont; ott a titkok és a tényleges rating-visszaigazolás ellenőrzése a releváns.
- Az e-mailben egy csillagra kattintás csak a megerősítő oldalt nyitja meg. A mentéshez külön rá kell kattintani az „Értékelés véglegesítése” gombra.
- A megerősítés után a „Vissza a WORLD SHARDS magazinhoz” link átviszi az e-mailes olvasói azonosítót a böngészőbe, így a webes és e-mailes értékelések ugyanahhoz az olvasóhoz tartoznak.

Új Supabase környezetben az e-mailküldő workflow csak az adatbázis és az Edge Function telepítése után indítható. A meglévő production telepítés állapotát mindig a kanonikus manifest és az aktuális Supabase audit alapján ellenőrizd.
