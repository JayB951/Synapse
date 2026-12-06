# WORLD SHARDS 2.0 – architekturális audit és átépítési terv

**Állapot:** audit alapján készült terv, implementáció előtt  
**Bázis:** `main` – 2026-12-06  
**Cél:** a napi 20/20-as kiadás megbízható, részlegesen újrafuttatható, megőrzött tartalommal működjön; a jelenlegi kiadások és a frontend folytonossága ne sérüljön.

## 1. Vezetői összefoglaló

A rendszer kinőtte az eredeti, kevés komponensű SYNAPSE-felépítést. A World Shards tartalmi termékké vált, de a kód és az üzemeltetés fokozatosan, több irányból bővült. A legnagyobb kockázat nem egy-egy rovat algoritmusa, hanem a felelősségek összecsúszása: a gyűjtés, a kiválasztás, az AI-generálás, a minőségellenőrzés, az állapotkezelés, a kiadás-összeállítás és a publikáció részben ugyanazokban a nagy modulokban és workflow-kban él.

**Ajánlás:** fokozatos, párhuzamos átépítés. Nem új, üres termék és nem „big bang” csere. A működő tartalmi logika, AGORA, frontend, adatbázis-adatok és kiadási archívum megőrzendő. A jelenlegi éles rendszer marad a forrásrendszer, amíg az új futási útvonal nem bizonyította a teljes 20/20-as működést.

## 2. Auditált jelenlegi állapot

### Repository

- Nyilvános repository: `JayB951/Synapse`, alapág: `main`.
- A vizsgált Git-fa 149 fájlt tartalmazott.
- 30 GitHub Actions workflow-fájl található a `.github/workflows` alatt.
- A két központi Python modul mérete:
  - `edition_processor.py`: kb. 153 KB / 3 671 sor.
  - `edition_builder.py`: kb. 58 KB / 1 552 sor.
- További nagy, önálló felelősségű modulok:
  - `resilient_storage.py`: kb. 29 KB.
  - `send_edition_email.py`: kb. 29 KB.
  - `database_mapper.py`: kb. 22 KB.
  - `monster_hunt_collector.py`, `music_collector.py`, `world_explorer_space_collector.py`, az M13/M14 gyűjtők és több AGORA-modul.
- A frontend egy nagy `frontend/app.js` fájlban tartalmazza a kiadásbetöltést, a cikkmegjelenítést, az AGORA-t, az értékelést, a visszajelzést és a kézi indítási folyamatokat.

### Jelenlegi fő adatfolyam

1. GitHub Actions indítja a gyűjtőket és a napi kiadási folyamatot.
2. A gyűjtők a `shard_content_items` táblába mentik a jelölteket.
3. Az `edition_builder.py` kiválasztja a napi rovatokat, létrehozza/frissíti a draft kiadást és a kiadási tételeket.
4. Az `edition_processor.py` feldolgozza a függő tételeket, AI-szöveget készít, rovat-specifikus ellenőrzéseket végez és állapotot ment.
5. A `publish_edition.py` ellenőrzi a teljességet, majd publikál.
6. A `send_edition_email.py` összeállítja és kiküldi az e-mailt.
7. A frontend a Supabase publikus olvasási felületéről tölti be a publikált kiadásokat.
8. A watchdog külön workflow-ként ellenőrzi a napi futást és a kézbesítést.

### Supabase

A projektben 18 publikus tábla található; mind a 18 esetében be van kapcsolva az RLS.

A táblák két, még mindig együtt élő adatdoménbe tartoznak:

- **Régi SYNAPSE kutatási adatmodell:** `sources`, `publications`, `publication_sources`, `authors`, `publication_authors`, `categories`, `publication_categories`, `collection_runs`, `user_feedback`.
- **WORLD SHARDS:** `shard_content_items`, `shard_editions`, `shard_edition_items`, `shard_article_feedback`, `shard_article_ratings`, `shard_agora_votes`, `shard_ai_quota_status`, `shard_manual_dispatches`, `shard_partial_publish_requests`.

A migrációs nyilvántartásban jelenleg két verzió szerepel, miközben az élő adatbázis 18 publikus táblát, több RPC-függvényt és több, külön SQL-fájlban dokumentált objektumot tartalmaz. Ez önmagában nem bizonyít hibás sémát, de **jelentős migrációs/forráskód-eltérés kockázatát** jelzi: az új környezet felépítése nem vezethető le egyértelműen a repository migrációs történetéből.

A Supabase advisor megállapításai:
- 12 táblán RLS aktív, de nincs policy. Ezek jelenleg nem feltétlenül nyilvánosak, de a szándékos hozzáférési modell és a backend/service-role használat dokumentálandó.
- 3 publikus SECURITY DEFINER RPC anon szerepkörből is végrehajtható. Ezek között vannak az AGORA-szavazási és értékelési végpontok. Mivel a frontendnek szüksége van nyilvános interakcióra, nem szabad vakon letiltani őket; külön jogosultsági és bemeneti validációs felülvizsgálat szükséges.
- 1 triggerfüggvény változó search_path figyelmeztetést kapott.
- 4 index nélküli idegen kulcs, 9 RLS initplan teljesítményfigyelmeztetés és 6 nem használt index jelzés van. Ezeket külön adatbázis-karbantartási munkacsomagban kell kezelni, nem az átépítés első lépéseként.

### Megfigyelt üzemeltetési tények

- A 2026-12-06-i kiadás végül 20/20 elemmel publikált, és a Battlefield célzott helyreállítása sikeres volt.
- A 2026-12-03-i kiadás adatbázis-metaadatai részleges publikációt jeleznek (18/20). Ez történeti kivétel a mostani teljes kiadási elvhez képest; a régi kiadást nem kell visszamenőleg módosítani, de az új rendszer alapértelmezésben nem kínálhat részleges publikálást.
- A GitHub Actions futási listában több, ugyanarra a commitra rövid időn belül induló tesztworkflow látható. A tesztfuttatásokat később össze kell vonni egy célzott CI-útvonalba, hogy egy commit ne indítson szükségtelenül sok párhuzamos workflow-t.
- A működő watchdogot nem módosítjuk az architekturális átépítés részeként.

## 3. Fő architekturális problémák

### P0 – Túl sok felelősség a központi modulokban

Az `edition_processor.py` jelenleg egyszerre kezeli:
- AI-szolgáltató hívásokat és fallbacket;
- promptépítést és JSON-normalizálást;
- közös minőségi severity-szabályokat;
- több rovat saját reviewerét és javítási logikáját;
- feldolgozási időkorlátokat és retry-t;
- Supabase állapotolvasást/írást;
- kiadási szintű feldolgozási vezérlést.

Az `edition_builder.py` a jelöltgyűjtésből, kiválasztásból, rovatösszetételből, draft-helyreállításból és kiadási pozíciók kezeléséből is részt vállal.

**Következmény:** egy rovatváltoztatás könnyen érintheti a teljes napi folyamatot; a célzott újrafuttatás nem elég tisztán leválasztott.

### P0 – A kiadás és a rovatfeldolgozás állapotai összefonódnak

A tartalomjelölt, a kiadási tétel, a feldolgozási eredmény és a publikációs állapot több táblán és JSON-metaadatokon keresztül kapcsolódik össze. A helyreállítás ezért jelenleg workflow-specifikus és néha kézi adatbázis-beavatkozást igényel.

**Cél:** minden rovatfeldolgozás idempotens, saját azonosítóval és saját állapotgéppel rendelkezzen; a kiadás csak ezekből álljon össze.

### P1 – Workflow-szaporodás és egymást átfedő vezérlési utak

A napi fő workflow mellett külön collector, edition builder/processor, M13/M14, zenei, AGORA, manuális részleges publikálási, Battlefield-helyreállítási és teszt-workflow-k is vannak. Egyes workflow-k történeti/egyszeri beavatkozásokat rögzítenek.

**Cél:** kevés, jól definiált workflow:
- napi orchestrator;
- rovat-/stage végrehajtó (újrafelhasználható, paraméterezett);
- publikáció + e-mail;
- watchdog (változatlanul hagyva);
- összevont CI.

Az egyszeri helyreállító workflow-kat nem kell eltávolítani azonnal. Először archiválni/dokumentálni kell őket, és csak bizonyítottan szükségtelen állapotban lehet kivezetni.

### P1 – Adatbázis-migrációs forrásigazság hiánya

A repository SQL-fájljai és a tényleges Supabase-séma között nincs egyetlen, teljes, reprodukálható migrációs lánc.

**Cél:** új migrációs alapvonal készítése az élő séma teljes auditja után. Az adatbázisra semmilyen destruktív művelet nem kerülhet a teljes séma- és adatmentés, valamint visszaállítási próba előtt.

### P1 – Tartalék tárolás túl sok helyen láthatatlanul jelenik meg

A `resilient_storage.py` a Supabase és SQLite fallback működését közös kliensréteg mögé rejti. Ez hasznos rendelkezésre állási mechanizmus, de a fallback és a Supabase közötti konzisztencia, szinkronizálás és hibajelzés külön komponens felelőssége kell legyen.

**Cél:** explicit tárolási adapter, naplózott fallback mód, idempotens szinkronizálás és egyértelmű „melyik példány a hiteles?” szabály. Az e-mailes/titkosított archívum továbbra is független visszaállítási forrás marad.

### P2 – Frontend monolit

Az `app.js` túl sok képernyő- és üzleti felelősséget tartalmaz. Ez jelenleg nem feltétlenül sürgős üzemi kockázat, de a kézi indítás, részleges publikálás, AGORA-interakció és olvasói funkciók könnyen egymásra hatnak.

**Cél:** szolgáltatásréteg + külön megjelenítő modulok; a frontend publikus olvasási útvonala maradjon kompatibilis az adatbázis átmeneti időszakában.

## 4. Célarchitektúra

A rendszer logikai moduljai:

1. **Orchestrator**
   - Napi kiadás azonosítása, határidő, stage-ek indítása, idempotencia.
   - Nem generál tartalmat és nem tartalmaz rovatlogikát.

2. **Collector adapters**
   - Forrásadatok lekérése és normalizálása.
   - Csak jelölt tartalmat írnak, nem publikálnak és nem küldenek e-mailt.

3. **Edition planner**
   - A 20 tételes szerkesztési terv és a rovatonkénti darabszámok meghatározása.
   - AGORA két blokkja külön, explicit tartalomtípusként szerepeljen, ne rejtett editor_note-konvencióként.

4. **Section workers**
   - Rovat-specifikus prompt, feldolgozás és rovat-specifikus tartalmi szabály.
   - Minden worker ugyanazt a bemeneti/kimeneti szerződést használja.
   - Egy worker újraindítása nem indítja újra a többit.

5. **AI gateway**
   - Egységes Gemini → Cloudflare → Groq sorrend.
   - Kvóta- és provider állapot, időkorlát, hibakategória, költség/kvóta napló.
   - Tartalmi minőségi elutasítás nem provider outage, ezért nem indíthat automatikus teljes provider-failovert.
   - Kézi, külön engedélyezett végső fallback csak a már elfogadott szabály szerint.

6. **Quality engine**
   - Közös severity: NONE / MINOR / MAJOR / CRITICAL.
   - NONE/MINOR átengedhető; MAJOR/CRITICAL célzott javítást kap, sikertelenség esetén blokkol.
   - AGORA külön, szigorúbb szerződést tart.
   - Terjedelem/formázás önmagában nem emelhető tartalmi MAJOR/CRITICAL hibává.

7. **Edition assembler**
   - A kész rovat-eredményekből összeállítja a napi kiadást.
   - Csak 20/20 kész és érvényes tétellel engedi a teljes publikációt.
   - A már elkészült tartalom soha nem generálódik újra pusztán azért, mert másik rovat hibázott.

8. **Publisher**
   - Egyetlen, atomikus/idempotens publikációs döntés.
   - Kiadásállapot és tételállapot tranzakciós konzisztenciája.
   - Nincs automatikus részleges publikáció.

9. **Delivery and archive**
   - E-mail csak sikeres publikáció után.
   - Idempotens kézbesítési nyugta, duplikált e-mail tiltása.
   - Titkosított archívum és visszaállítás külön szolgáltatásként.

10. **Read API / frontend**
    - Publikált kiadások olvasása, archívum, AGORA-szavazás, értékelés és visszajelzés.
    - A secret/service key kizárólag szerveroldalon marad.

11. **Observability**
    - Rovat-, stage-, provider- és kiadásszintű korrelációs azonosítók.
    - Hiba esetén egyértelmű: melyik rovat, melyik stage, melyik provider, miért, milyen javítás történt.
    - A watchdog változatlanul működik, és csak a stabil új kimeneti szerződésre tér át külön, későbbi validáció után.

## 5. Javasolt cél-adatmodell

Az első átépítési iterációban nem szükséges minden jelenlegi táblát átnevezni vagy lecserélni. A következő logikai entitásokat kell egyértelművé tenni:

- `content_candidates`: forrásból gyűjtött, normalizált, még nem kiadáshoz kötött tartalom.
- `editions`: napi kiadás, dátum, állapot, verzió.
- `edition_sections`: a napi kiadás rovatainak állapota és elvárt darabszáma.
- `section_runs`: egy rovat egy adott napi feldolgozási kísérlete; provider, promptverzió, státusz, hibaok.
- `edition_items`: a rovat által előállított és a kiadásba kapcsolt konkrét tartalom.
- `quality_reviews`: reviewer verzió, severity, kritériumok, javítási kísérletek.
- `provider_daily_usage`: napi kvóta- és provider állapot.
- `delivery_receipts`: e-mail/egyéb kézbesítés idempotens nyugtája.
- `edition_archives`: archívum metaadata és visszaállíthatósága.

Ezek logikai nevek; a migráció során lehet, hogy a jelenlegi `shard_*` táblák bővítése biztonságosabb, mint új táblák azonnali létrehozása. A pontos döntéshez minden jelenlegi indexet, policyt, triggert, RPC-t és adatkapcsolatot fel kell térképezni.

## 6. Migrációs stratégia – éles működés megszakítása nélkül

### 0. szakasz – Biztonsági alapvonal

- Repository és Supabase séma/adataudit archiválása.
- Aktuális `main` SHA és napi workflow-konfiguráció rögzítése.
- A december 6-i és az azt megelőző publikált kiadások, értékelések, szavazatok és archívumok megőrzése.
- Visszaállítási próba egy külön Supabase fejlesztői branch/projekt példányon.
- A napi workflow, watchdog és e-mail folyamat változatlan marad.

### 1. szakasz – Kódhatárok kialakítása, viselkedésváltozás nélkül

- Közös adatmodellek és típusos feldolgozási szerződések.
- AI gateway kiemelése a központi processorból.
- Quality engine kiemelése.
- Storage adapter és kiadási repository kiemelése.
- A meglévő függvények kezdetben adaptereken keresztül továbbra is hívhatók.
- Minden változás a külön `architecture/world-shards-2.0` ágon vagy új feature ágon történjen; éles `main`-re csak ellenőrzött PR kerülhet.

### 2. szakasz – Rovat-worker modell

- Rovat-specifikus logika külön modulokba kerül.
- Egységes bemeneti/kimeneti adatmodell.
- Rovatfuttatás idempotens az edition date + section code + input version kulcson.
- Kész rovat újrapróbáláskor nem generálódik újra.
- AGORA-t külön, magas minőségi szintű migrációs csomagként kezeljük; tartalmi szabályai nem lazulnak.

### 3. szakasz – Orchestrator és workflow egyszerűsítés

- A napi workflow csak vezényel: restore → collect/checkpoint → plan → section workers → assemble → publish → deliver.
- A workflow-k száma csökken, de a watchdog változatlan marad.
- A régi workflow-kat először inaktívvá/archiválttá tesszük; törlés csak a párhuzamos üzem és a visszaállítási időszak után.

### 4. szakasz – Adatbázis és frontend

- Teljes migrációs alapvonal és staging adatbázis.
- RLS/policy/RPC audit, SECURITY DEFINER végpontok célzott felülvizsgálata.
- Frontend szolgáltatásréteg és komponenshatárok.
- A publikus lekérdezési szerződés kompatibilis marad, amíg a frontend átállása le nem zárult.

### 5. szakasz – Párhuzamos próba és átállás

- Legalább egy teljes, 20/20-as kiadás staging környezetben, külső AI-kvóta felesleges elégetése nélkül, ahol a generált tartalom fixture-ből/archívumból visszajátszható.
- Hibainjektálás: egy rovat hibázik; a többi kész rovat és AGORA változatlan marad.
- Célzott rovat-helyreállítás és újrapublikálási idempotencia ellenőrzése.
- E-mail csak egyszer, publikáció után mehet ki.
- Éles átállás csak akkor, ha a teljes szerződés megfelel és a visszaállítás tesztelt.

## 7. Elfogadási feltételek

Az új rendszer nem tekinthető késznek, amíg az alábbiak mind nem teljesülnek:

1. Pontosan 20/20 tartalmi elem készül, a kiadás nem publikálható hiányosan.
2. Egyetlen rovat hibája nem törli és nem generálja újra a többi kész rovatot.
3. AGORA magyar és nemzetközi blokkja külön állapotban megőrződik, és szigorú minőségi kapuja változatlan.
4. A közös severity szabály minden rovatnál azonosan érvényesül, az AGORA kivételével.
5. Gemini → Cloudflare → Groq sorrend és kvótakezelés központilag működik.
6. Tartalmi minőségi hiba nem vált ki teljes provider-failovert.
7. A kiadás és e-mail publikációja idempotens; ugyanarra a dátumra nincs duplikált publikáció vagy kézbesítés.
8. A kész tartalom adatbázis-/SQLite-fallback és titkosított archívum útvonalon visszaállítható.
9. A frontend olvasási, AGORA-szavazási, értékelési és visszajelzési funkciói megmaradnak.
10. A watchdog 06:05 körüli jelzése és diagnosztikai képessége nem romlik.
11. Új fejlesztői/staging környezet felépíthető a repository migrációiból.
12. A rendszer napi futása nem igényel kézi beavatkozást.

## 8. Kockázatok és nem célok

- **Nem cél** a rovatok tartalmi újratervezése. A meglévő elfogadott szerkesztési szabályok maradnak.
- **Nem cél** a frontend vizuális újratervezése.
- **Nem cél** a watchdog átírása.
- **Nem cél** a Supabase-adatok azonnali átköltöztetése vagy törlése.
- **Nem cél** új AI-szolgáltató vagy fizetős infrastruktúra bevezetése.
- **Kiemelt kockázat:** a jelenlegi adatbázis-séma és a migrációs történet nincs teljesen összhangban; ezért a DB-átalakítás csak külön, visszaállítási próbával történhet.
- **Kiemelt kockázat:** az AGORA tartalmi szabályai a legérzékenyebbek; az átépítés során a jelenlegi elfogadott viselkedést kell megőrizni.
- **Kiemelt kockázat:** a napi workflow több történeti és speciális ágat tartalmaz; a régi ágak kivezetése előtt minden trigger és függőség feltérképezendő.

## 9. Azonnali következő munkacsomag

1. A jelenlegi `main` kódjának és Supabase-sémájának változatlan biztonsági snapshotja.
2. A napi workflow teljes lépés-/függőséggráfja, minden trigger és egyszeri workflow címkézése.
3. A jelenlegi adatbázis összes policyjének, indexének, triggerének, RPC-jének és migrációjának forráskódhoz kötött leltára.
4. A `edition_processor.py` felelősségeinek modulonkénti bontása és függőségi térképe.
5. Az új architektúra első, viselkedésváltozás nélküli modulhatárainak kialakítása egy külön ágon.

**Biztonsági szabály:** amíg a staging rendszer nem teljesítette a 20/20-as elfogadási feltételeket, a jelenlegi `main` marad az éles napi kiadás egyetlen forrása.

## 10. Megvalósítási napló – 2026-12-06

### 1. modulhatár: közös minőségpolitika – elkészült

- Új modul: `world_shards/quality_policy.py`.
- Kiemelve: `QualityGateError`, `editorial_quality_severity`, `editorial_quality_passes`.
- Az `edition_processor.py` kompatibilitási újraexporttal őrzi a régi importfelületet.
- A severity-szabályok működése nem változott.

### 2. modulhatár: AI provider transport gateway – elkészült

- Új modul: `world_shards/ai_gateway.py`.
- A központi processor Gemini, Cloudflare és Groq hálózati hívásait ezen a modulon keresztül végzi.
- A szolgáltató kiválasztása továbbra is a meglévő section-level vezérlés feladata; a gateway nem dönt szolgáltatói sorrendről.
- A Groq meglévő, kvóta- és TPM-kezelő kliense maradt a tényleges Groq transport; a gateway explicit adapterként delegál neki.
- A Cloudflare és Gemini napi kvótajelző callbackje megmaradt.
- A régi `call_gemini` és `call_cloudflare_text_fallback` függvények kompatibilitási wrapperként megmaradtak, így a rovatlogika és a régi tesztek hívási felülete nem változott.
- A tartalmi minőségi elutasítás továbbra sem szolgáltatói hiba, nem vált ki automatikus provider failovert.
- A központi processor provider transport része kb. 10 KB-ról 1,8 KB wrapperréteg méretűre csökkent; a teljes fájl kb. 152 KB-ról 144 KB-ra csökkent.

### Ellenőrzés

- A teljes WORLD SHARDS Reliability Regression Tests workflow sikeresen lefutott.
- Run: `47655899056`, branch: `critical-reliability-world-shards-2.0-ai-gateway`.
- Sikeres lépések többek között: Python compile, napi publikáció és watchdog szerződés, Gemini/Cloudflare/Groq failover, Groq kvótakezelés, AGORA helyreállítási és reziliencia tesztek, tartalmi minőség, archívum, SQLite fallback, kiadás-idempotencia, frontend JavaScript szintaxis, resumable checkpoint és globális deduplikáció.
- Külön új regressziós tesztek ellenőrzik a Gemini gateway sématovábbítását és a napi kvóta callbacket.
- A futás nem hívott külső AI szolgáltatót és nem módosított éles adatot.

**Élesítési állapot:** továbbra is csak a külön architekturális munkágon dolgozunk. A `main`, a napi workflow, a Supabase és a watchdog változatlan.
