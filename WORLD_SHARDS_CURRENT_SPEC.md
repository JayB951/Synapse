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

### 4.1 Napi szerkezet

- Két tartalmi blokk van: Magyar AGORA és World AGORA; együtt egy logikai rovat.
- Magyar AGORA: egy magyar hír és pontosan két különböző történelmi személy.
- World AGORA: egy nemzetközi hír és pontosan két, a magyartól is különböző történelmi személy.
- Napi összesen két hír és négy különböző történelmi személy.
- A két blokk a kiadás elején, egymás mellett jelenik meg.
- A World AGORA teljes megjelenítendő szövege magyar; a fordítás külön tényhűségi és természetes magyar nyelvi ellenőrzést kap.

### 4.2 Kötelező tartalom személyenként

Mind a négy történelmi személyhez külön-külön szükséges:
1. **Önálló, hírspecifikus vélemény:** a személy dokumentált gondolkodásából és történeti profiljából következő, a konkrét hírre reagáló álláspont. A jelenlegi determinisztikus kapu 4–5 mondatot és 60–150 szót vár el.
2. **Provokatív visszakérdezés:** személyre szabott, konkrét, a hírhez kötött kérdés. A jelenlegi determinisztikus kapu legalább 6 szót és kérdőjelet követel meg.
3. **Bizonyítékalap:** személyenként történeti bizonyítékjegyzetek és történeti forrás-URL-ek, továbbá a konkrét hírhez tartozó forrás-URL-ek szükségesek.

A vélemény nem lehet általános, névhez rendelt bölcsesség vagy mai politikai kategóriákba kényszerített szerepjáték. A történeti nézeteket dokumentált művek, beszédek, levelek, döntések és megbízható történeti feldolgozások alapján kell rekonstruálni. Kitalált szó szerinti idézet nem használható; hipotetikus mai értelmezésként kell bemutatni a jelenkori hírre adott reakciót.

### 4.3 A két szereplő vitája

- Mindkét AGORA-blokk két személye között külön VITA-zárás szükséges.
- A VITA 2–3 mondatból és 25–70 szóból áll a jelenlegi determinisztikus QA szerint.
- A vita mindkét személy konkrét álláspontjára reagáljon, nevezze meg az érvek közötti ellentétet; ne pusztán két vélemény egymás mellé helyezése legyen.
- Nem kötelező közös nevezőre jutni vagy mesterséges győztest hirdetni. A vita a valódi nézetkülönbséget és annak következményeit mutassa meg.

### 4.4 Hír- és forráskövetelmények

- Naponta pontosan egy magyar és egy nemzetközi esemény szerepelhet; a két eseménynek különböznie kell.
- A hírek legfeljebb 72 órásak lehetnek.
- Egy hír elfogadásához **legalább egy azonosítható, ellenőrizhető forrás és annak eredeti cikk-URL-je elegendő**. A publikált cikkben **pontosan egy forráshivatkozást** kell feltüntetni. Két független kiadó vagy két URL nem kötelező.
- Ez a terméktulajdonos által 2026-12-08-án jóváhagyott módosítás felülírja az AGORA korábbi M5 dokumentációjának két független kiadót és két eredeti URL-t előíró szabályát. A régi dokumentumot a dokumentumtakarítás során ehhez kell igazítani vagy egyértelműen elavultként megjelölni.
- A World AGORA magyar fordításának tartalmaznia kell a magyar címet és a kiemelt cikkösszefoglalót; a külön fordítási bírálatnak tényhűséget, természetes magyar nyelvet és teljességet kell jóváhagynia.
- A történelmi személyek nem ismétlődhetnek a Magyar és World AGORA között ugyanabban a kiadásban. A korábbi kiadások közötti ismétlődés kizárásának időablakát a meglévő kód szerint kell auditálni.

### 4.5 Az AGORA meglévő minőségkapuja – normatív ellenőrzési lista

A specifikáció nem vezet be új, párhuzamos AGORA-kaput: a meglévő `agora_editorial_qa.py` és `agora_quality_gate.py` az irányadó implementációs alap. A minőségkapu az alábbiakat ellenőrzi:

**Determinista szerkesztői QA (`AGORA_TWO_VOICE_QA_M2`):**
- mindkét hír eseményazonosítója és a saját Magyar / nemzetközi scope helyes;
- frissesség (72 óra), forrás és URL;
- World AGORA magyar fordítása, valamint külön fordítási editorial review: approved, factual fidelity, natural Hungarian, complete translation;
- blokkonként pontosan két különböző történelmi személy és két különálló álláspont;
- a négy személy egyedisége a napi kiadáson belül;
- személyenként 4–5 mondat, 60–150 szó;
- személyenként konkrét provokatív kérdés, legalább 6 szóval és kérdőjellel;
- személyenként történeti bizonyítékjegyzet, történeti forrás-URL és hírforrás-URL;
- blokkonként 2–3 mondatos, 25–70 szavas VITA;
- a VITA mindkét állásponttal érdemi szöveges kapcsolatot mutat és kifejezett ellentétet/ellenérvet jelez;
- a csomag metaadatai szerint két személyes vélemény és egy VITA-zárás készült;
- a magyar és nemzetközi hír nem lehet ugyanaz az esemény.

**Közös offline export QA (`agora_offline_qa.py`):**
- a minőségkapu az adapter által ténylegesen publikálásra előkészített két rekordot is ellenőrzi, még a Supabase-mentés előtt;
- pontosan egy `agora_hungary` és egy `agora_world` rekord készülhet, azonos kiadási dátummal és külön eseményazonosítóval;
- mindkét rekordban pontosan egy érvényes, a rekord fő forrás-URL-jével egyező megjelenített forráshivatkozás van;
- mindkét rekordban két történelmi személy, a napi négy személy között nincs ismétlődés;
- a négy vélemény, kérdés és VITA a publikációs törzsben is szerepel, megfelel a fenti terjedelmi és szerkezeti szabályoknak, és nem duplikált;
- minden személy történeti bizonyítékjegyzete, történeti forrás-URL-je és hírforrás-URL-je megőrződik a rekord metaadataiban;
- ugyanezt a validátort futtatja a publikálás utáni, read-only Supabase-audit is; ez a már tárolt rekordok publikált státuszát és tényleges tartalmát vizsgálja;
- az offline QA nem generál, nem javít és nem ír át tartalmat, valamint nulla AI-hívást végez. Hibát jelent, nem indít automatikus újragenerálást.

**Független AI-szemantikai bírálat (`agora_quality_gate.py`):**
- a teljes magyar AGORA-anyag természetes, idiomatikus, közérthető nyelvezetű;
- mind a négy vélemény belsőleg koherens és a konkrét hír tényeiből indul ki;
- a történelmi álláspont valóban az adott személy dokumentált elveiből következik, nem pusztán névhez rendelt általános bölcsesség;
- nincs önellentmondás, idegen elvnek tulajdonítás vagy forrás nélküli tényállítás;
- a VITA ténylegesen reagál a másik konkrét érveire, megnevezi a nézetkülönbséget, nem pusztán összefoglal két álláspontot;
- az összes szemantikai részfeltételnek teljesülnie kell mindkét AGORA-blokkban.

**Blokkolási és diagnosztikai szabály:**
- Bármely kötelező determinisztikus vagy szemantikai ellenőrzés hibája blokkolja az AGORA mentését.
- Ha a Gemini, Cloudflare AI és Groq közül egyik sem tudja elvégezni a független szemantikai bírálatot, de a determinisztikus AGORA QA minden ellenőrzése sikeres, a kiadás publikálható. A szemantikai bírálat eredménye `unknown`/nem mérhető; ezt tilos sikeres szemantikai bírálatként feltüntetni.
- A WatchDog számára a szerkezeti-szerkesztői és a független szemantikai ellenőrzés külön strukturált minőségkapu-eseményként naplózandó.
- A szemantikai bírálat tényleges elutasítása (`approved=false`) továbbra is blokkolja az AGORA-t; kizárólag a bíráló szolgáltatás elérhetetlensége/kvótakimerülése kezelhető `unknown` állapotként, a sikeres determinisztikus QA feltételével.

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
- A WatchDognak a kvótakimerülés okát is vizsgálnia kell: szolgáltató, modell, rovat/művelet, mért tokenek és hívásszám, sikertelen próbálkozások és a szolgáltató tényleges hibaüzenete alapján. Külön kell választania a napi kvótakimerülést, a perces rate limitet, a hálózati időtúllépést/503-as szolgáltatói kiesést, a hibás modellválaszt és az érvénytelen modellválaszt. A keretmaradék nem becsülhető, ha a szolgáltató nem teszi lekérdezhetővé.
- A napi elszámolásnak minden, ugyanazon napi kvótát használó workflow-t figyelembe kell vennie. Az AGORA külön előnézeti workflow-ja nem generálhat új tartalmat és nem hívhat AI-szolgáltatót; a napi kiadás után, kizárólag olvasási jogosultsággal, a Supabase-ban tárolt két AGORA-rekordot kell determinisztikusan ellenőriznie. Ha az adatbázis-telemetria hiányzik, a WatchDog a workflow-naplókból állíthat vissza részleges adatot, de ezt kifejezetten részlegesként kell jelölnie.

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
| DEC-004 | AGORA forráskövetelmény: korábbi M5 két független kiadót és két URL-t írt elő, a jelenlegi QA legalább egy forrást ellenőriz. | **Lezárva 2026-12-08:** egy ellenőrizhető forrás és egy eredeti cikk-URL elegendő; a publikált cikkben pontosan egy forráshivatkozás szerepel. A korábbi kétforrásos szabályt ez a döntés felülírja. |
| DEC-005 | AGORA szemantikai bírálat hiánya szolgáltatói kvótakimerülés vagy elérhetetlenség miatt. | **Lezárva 2026-12-08 (B opció):** ha a determinisztikus QA sikeres, a kiadás publikálható; a szemantikai bírálat `unknown` állapotként naplózandó, és nem jelenhet meg sikeres bírálatként. Ha a bírálat lefut és elutasít (`approved=false`), az továbbra is blokkol. |

## 11. Karbantartási szabály

- Ezt a fájlt kell frissíteni minden jóváhagyott termékszabály-változáskor.
- Új követelmény nem kerülhet külön, párhuzamos „current spec” dokumentumba.
- Régi dokumentumokat csak akkor lehet törölni vagy átirányítani, ha tartalmuk átkerült ide, és az esetleges ütközéseket a felhasználó eldöntötte.
- A teljes audit minden megállapítása hivatkozzon erre a specifikációra és az azt bizonyító konkrét implementációra.
