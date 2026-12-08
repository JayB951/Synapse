# WORLD SHARDS – CURRENT CANONICAL SPECIFICATION

**Dokumentum státusza:** aktuális kanonikus specifikáció, első konszolidált kiadás  
**Alapág:** `main`  
**Alap commit:** `f7950772e923cca1a3713715b332e4deb6f0d6a9`  
**Spec-verzió:** 1.0-draft  
**Időzóna:** Europe/Budapest

> Ez az egyetlen normatív termék- és működési specifikáció. A kód a tényleges implementáció bizonyítéka, de önmagában nem írhatja felül az itt rögzített, felhasználó által jóváhagyott termékszabályokat. Ütközés esetén a kérdés nyitott marad mindaddig, amíg a terméktulajdonos döntést nem hoz.

## 1. Elsődleges szabályok

1. A napi kiadás szerkezetének egyetlen gépi forrása az `edition_schedule.py` manifestje.
2. A napi kiadás **19 tartalmi elemből és 13 logikai rovatból** áll.
3. Az AGORA **két tartalmi blokk**: Magyar AGORA és World AGORA. Ezek együtt **egy logikai rovatnak** számítanak.
4. A teljes publikáló, a kézi részleges publikáló, a frontend és a diagnosztika nem tarthat fenn egymástól független, kézzel beírt napi elemszámot. Ahol a napi elvárt elemszám szükséges, azt a dátumhoz tartozó manifestből kell meghatározni.
5. Ha dokumentumok, korábbi döntések vagy implementációk ellentmondanak egymásnak, nem szabad önkényesen választani. Az eltérést fel kell venni a nyitott döntések közé, és a felhasználótól kell megkérdezni, melyik maradjon.
6. Éles adatbázis- vagy Edge Function-változtatás nem része a specifikáció létrehozásának; ilyen módosítás külön jóváhagyást igényel.

## 2. Napi kiadás manifestje

### 2.1 Állandó rovatok

| Logikai rovat / manifest-kulcs | Tartalmi elemek |
|---|---:|
| Research Frontier | 6 |
| Art of the Day | 1 |
| WHAT IF | 1 |
| VS. | 1 |
| Music of the Day | 1 |
| World Explorer | 1 |
| Language of the Day | 1 |
| CISA Daily Challenge | 1 |
| **Állandó összesen** | **13** |

### 2.2 Nap szerinti rotáció

Minden nap a dátum napjának párossága alapján az alábbi két négyes csoport egyik aktív:

| Páros nap | Páratlan nap |
|---|---|
| The Thinker | Fundamentals |
| Unsolved | Battlefield |
| Kapitány a hídon / Captain Bridge | Monster Hunt |
| Closing – comic | Closing – joke |

A záró blokk adatbázis-kódja a jelenlegi implementációban `closing`; a manifest logikai kulcsként csak az adott naphoz tartozó comic vagy joke típust aktiválja.

### 2.3 AGORA és számlálás

- Magyar AGORA: 1 tartalmi blokk.
- World AGORA: 1 tartalmi blokk.
- Mindkettő a jelenlegi adatmodellben a `research_frontier` adatbázis-rovatkód alatt tárolódik, tartalomtípus-metaadattal megkülönböztetve.
- A két AGORA-blokk a kiadás elején, egymás mellett jelenik meg.
- Az AGORA 2 tartalmi elem, de 1 logikai rovat.
- Összesítés: 13 állandó tartalmi elem + 4, nap szerint rotáló tartalmi elem + 2 AGORA-blokk = **19 tartalmi elem**. A logikai rovatok száma: 8 állandó rovat + 4 rotáló rovat + 1 AGORA-rovat = **13 logikai rovat**.

A gépi manifest jelenlegi kulcsai:
- `ALWAYS_COUNTS`
- `AGORA_COUNTS`
- `EVEN_COUNTS`
- `ODD_COUNTS`
- `edition_manifest()`
- `expected_counts()`
- `expected_item_count()`

**Kanonikus számlálási invariáns:** `edition_manifest(date)["planned_item_count"] == 19`; `sum(expected_counts(date).values()) == 19`; az AGORA két adatbázissorát a logikai rovatellenőrzés egyetlen AGORA-rovatként kezeli.

### 2.4 Dátumhoz kötött rotációk

A jelenlegi manifest determinisztikusan, kiadási dátumból választ:
- World Explorer típust: destination / life / exoplanet.
- Language of the Day témát: egyptian / quenya / klingon.
- A záró tartalom típusát a nap párossága határozza meg.

Újrafuttatáskor ugyanahhoz a dátumhoz ugyanaz a rotáció tartozik.

## 3. Publikációs és helyreállítási szabályok

### 3.1 Normál publikáció

- A teljes publikációt a dátumspecifikus manifesthez kell mérni.
- A logikai rovatok hiányát kell számolni, nem pusztán a hiányzó adatbázissorokat.
- A két AGORA-blokk hiánya együtt egy logikai rovat hibája; az egyik blokk hiánya szintén AGORA-rovat hibának számít.
- A jelenlegi publikációs tesztek szerint legfeljebb 3 hiányzó logikai rovat mellett a kiadás publikálható; 4 hiányzó logikai rovat blokkolja.
- Egy rovaton belüli több hiányzó tartalmi elem nem növeli a hibás logikai rovatok számát.

### 3.2 Kézi részleges vészpublikáció

A jelenlegi kód és korábbi felhasználói döntés alapján:
- kizárólag kézi indítási kérésre;
- kizárólag az aznapi budapesti kiadásra;
- csak akkor, ha a Gemini, Cloudflare és Groq napi kvótakimerülése egyaránt igazolt;
- csak teljesen feldolgozott, cím/összefoglaló/törzsszöveg mezőkkel rendelkező tételek kerülhetnek bele;
- duplikált forrásrekord vagy duplikált kiadási pozíció nem fogadható el;
- az elvárt pozíciótartomány 1–19, a napi manifest alapján;
- az archívum mentése és a publikáció utóellenőrzése kötelező.

A kézi részleges publikáció nem helyettesíti a normál automatikus publikációt. Ha mind a 19 elem kész, a normál publikációs útvonalat kell használni.

## 4. AGORA – aktuális termékszabály

- Két tartalmi blokk van: Magyar AGORA és World AGORA.
- A két blokk együtt egy logikai rovat.
- A kiválasztásnak eseményhez/hírhez kötöttnek és relevanciaalapúnak kell lennie.
- A Magyar AGORÁBAN két történelmi személy dolgozza fel a magyar hírt; a World AGORÁBAN két történelmi személy a nemzetközi hírt. Ez napi összesen négy történelmi személyt jelent.
- Mind a négy személynek külön, önálló és karakterhű véleményt kell megfogalmaznia a saját híréről. Ezek az egyéni vélemények önmagukban is kötelező tartalmi elemek.
- Az egyéni vélemények után mindkét AGORA-blokkban a két szereplőnek egymással is vitába kell szállnia: reagálniuk kell egymás konkrét állításaira és érveire. A vita nem helyettesíti és nem olvaszthatja össze a két egyéni véleményt.
- A napi eredmény tehát két hír, négy önálló történelmi álláspont és két, két-két szereplős, egymás érveire épülő vita.
- A két személy kiválasztása és a tartalmi minőség szigorú AGORA-specifikus minőségkapu alá tartozik. A kapunak külön ellenőriznie kell (1) mindkét személy önálló, karakterhű véleményének meglétét és érdemi tartalmát, valamint (2) a köztük zajló, egymás konkrét érveire reagáló vita meglétét és koherenciáját. Bármelyik rész hiánya minőségi hibának számít; egy általános, egymásra nem reagáló kétkommentáros blokk nem teljesíti a vitakövetelményt.
- A World AGORA magyar fordítása kötelező; hiányos fordítás nem jelenhet meg az angol eredeti helyett.
- A két blokk a frontend/kiadás elején, egymás mellett jelenjen meg a jóváhagyott elrendezés szerint.
- A személyek ismétlődésének kizárására vonatkozó pontos időablakot és a kivételszabályokat a tényleges kód és korábbi döntések összevetése után kell véglegesíteni, ha azok nem egyértelműek.

## 5. AI-szolgáltatók és tokenmérés

A jelenlegi AI-szolgáltatói készlet:
- Gemini
- Cloudflare AI
- Groq

Elvárások:
- közös AI gateway/router és szolgáltatói fallback;
- kvóták figyelése és a kvótakimerülés naplózása;
- tokenhasználat rovatonkénti és szolgáltatónkénti mérése;
- az AGORA egy logikai rovatként jelenik meg a rovatonkénti elszámolásban;
- a mért, becsült és ismeretlen tokenértékeket meg kell különböztetni;
- a sikertelen AI-hívások is diagnosztikai események;
- a tartalmi minőség elutasítása nem azonos szolgáltatói kieséssel, nem válthat ki automatikus provider-failovert.

A pontos provider-prioritást, retry- és kvótaszabályokat az aktuális `world_shards/ai_gateway.py`, `ai_provider_fallback.py` és `gemini_budget.py` implementációval kell egyeztetni; eltérés esetén döntést kell kérni.

## 6. Minőségkapuk

- A rovatok minőségellenőrzése elkülönített, rovat-specifikus szabályokra épül.
- Az AGORA külön, szigorú minőségkaput használ.
- A minőségkapu eredménye géppel olvasható WatchDog-eseményként naplózandó.
- A kapu eredményét és a próbálkozás sorszámát meg kell őrizni; hiányzó telemetria nem jelent automatikus sikeres ellenőrzést.
- A minőségkapu hibája és az AI-provider technikai hibája külön kategória.
- Egy rovat helyreállítása nem írhatja felül a többi, már elfogadott rovatot.

A rovatonkénti pontos elfogadási kritériumokat a jelenlegi handler- és validator-kód alapján kell kiegészíteni; a specifikáció nem találhat ki új tartalmi szabályokat.

## 7. WatchDog és napi működés

- A WatchDog külön diagnosztikai workflow.
- Feladata a napi futás, a publikációs állapot, a hiányzó rovatok, a minőségkapuk, a szolgáltatói/kvótaadatok és az e-mail folyamat diagnosztikája.
- A tervezett reggeli jelzési cél 06:05 Budapest idő szerint.
- Riasztás nem küldhető pusztán azért, mert egy futás még folyamatban van, ha a kiadás a határidőn belül sikeresen publikálódik.
- SMTP elfogadás nem bizonyítja önmagában a végfelhasználói inbox-kézbesítést.
- A WatchDog nem alakítható át repo-független monitorrá; a felhasználó workflow-alapú jelzést kért.

A végleges riasztási feltételeket, schedule-öket és triggerkombinációkat a workflow-k aktuális állapotával kell ellenőrizni.

## 8. Frontend és adatmodell

- A frontend a publikált kiadásokat és azok tételeit jeleníti meg.
- Az AGORA két blokkja a kiadás elején, két hasábban jelenik meg.
- A kézi rovat-helyreállítás a hibás rovatra korlátozódik; a kész rovatokat meg kell őrizni.
- A felhasználó által elfogadott helyreállítási modellben legfeljebb 3 hibás rovat esetén a napi kiadás publikálható; 4 vagy több esetén nem.
- A rovatok és az AGORA aktuális adatbázis-kódolása a tényleges Supabase-sémához kötött; sémaátalakítás csak külön audit és jóváhagyás után történhet.

## 9. Bizonyítékforrások és végrehajtási hierarchia

A specifikáció fenntartása során minden lényeges állítást az alábbiakhoz kell kötni:
1. Felhasználó által jóváhagyott aktuális termékszabály.
2. Aktuális `main` implementáció (fájl, függvény, teszt).
3. Aktuális workflow-definíció és futási bizonyíték.
4. Éles Supabase-séma/Edge Function tényleges állapota.

Régi tervdokumentum nem tekinthető önmagában aktuális termékszabálynak. Ha ellentmond az itt rögzített szabálynak, az ellentmondást fel kell venni a döntési naplóba; a régi dokumentumot nem szabad csendben átírni vagy törölni.

## 10. Nyitott döntések / ütközések

| Azonosító | Ütközés vagy hiányzó bizonyíték | Állapot |
|---|---|---|
| DEC-001 | A régi `WORLD_SHARDS_2_0_ARCHITECTURE.md` 20/20-as célt és alapértelmezésben részleges publikáció nélküli modellt ír, miközben az aktuális manifest 19 elemes, és a későbbi működési döntések legfeljebb 3 hibás logikai rovatot engednek. | A 19-es elemszám a felhasználó által megerősítve. A részleges publikációs elv és a régi tervdokumentum státusza külön egyeztetendő; a dokumentumot egyelőre nem töröljük. |
| DEC-002 | Az AGORA szereplőszámának értelmezése: két személy hírenként vagy két személy összesen. | **Lezárva:** két személy a Magyar AGORÁBAN és két személy a World AGORÁBAN; mind a négyen önálló véleményt adnak, majd mindkét pár külön vitát folytat egymással. |
| DEC-003 | A régi architektúra-leírás és a jelenlegi main közötti egyéb eltérések (adatbázis, workflow, rovatfeldolgozás, minőségkapuk). | Teljes audit szükséges; addig nincs automatikus törlés vagy éles módosítás. |

## 11. Karbantartási szabály

- Ezt a fájlt kell frissíteni minden jóváhagyott termékszabály-változáskor.
- Új követelmény nem kerülhet külön, párhuzamos „current spec” dokumentumba.
- Régi dokumentumokat csak akkor lehet törölni vagy átirányítani, ha tartalmuk átkerült ide, és az esetleges ütközéseket a felhasználó eldöntötte.
- A teljes audit minden megállapítása hivatkozzon erre a specifikációra és az azt bizonyító konkrét implementációra.
