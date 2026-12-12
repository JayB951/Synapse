# WORLD SHARDS – CURRENT CANONICAL SPECIFICATION

**Dokumentum státusza:** egyetlen kanonikus projekt-manifest és működési specifikáció; teljes rendszer-audit alapján frissítve 2026-12-10  
**Alapág:** `main`  
**Audit alapjául szolgáló main commit:** `9af4f22a1b2e77ffdf6c655faa26ab27aefaee08`  
**Auditjavítások main merge commitje:** `6f9b47463d135299a4e380b820069a8b46d093d7`  
**WatchDog és cron javítások main merge commitje:** `bdecc4431369f0e353f7f3816faeb874cd152a8f`  
**Aktuális main HEAD az audit lezárásakor:** `bdecc4431369f0e353f7f3816faeb874cd152a8f`  
**Spec-verzió:** 1.17  
**Időzóna:** Europe/Budapest

> Ez az egyetlen normatív termék- és működési specifikáció. A kód a tényleges implementáció bizonyítéka, de önmagában nem írhatja felül az itt rögzített, felhasználó által jóváhagyott termékszabályokat. Ütközés esetén a kérdés nyitott marad mindaddig, amíg a terméktulajdonos döntést nem hoz.

## 0. Dokumentumhierarchia és forrásigazság

Ez a fájl, a WORLD_SHARDS_CURRENT_SPEC.md, a World Shards egyetlen normatív projekt-manifestje és teljes működési specifikációja. Ebben szerepelnek a jóváhagyott termékelvárások, az adat- és rovatmodell, az üzemeltetési folyamatok, az elfogadási feltételek, az auditmegállapítások és a javítási sorrend.

- **Gépi napi manifest:** az edition_schedule.py kizárólag a dátumfüggő napi rovatösszetétel és számlálás végrehajtható forrása. A kód és e dokumentum nem térhet el egymástól.
- **AGORA_IMPLEMENTATION.md:** AGORA implementációs melléklet; részletezheti a kód működését, de nem vezethet be ettől eltérő termékszabályt.
- **supabase/MIGRATIONS.md:** technikai migrációs és visszaállítási runbook; nem írhatja felül a manifest adatmodelljét vagy production állapotát.
- **supabase/EMAIL_RATINGS_SETUP.md:** egyszeri telepítési runbook; nem írhatja felül az aktuális e-mail- és értékelési működési szerződést.
- A fenti kiegészítő dokumentumok csak végrehajtási részleteket tartalmazhatnak. Ha eltérés van, a konfliktust ebben a manifestben kell rögzíteni, és a terméktulajdonos döntése után itt kell átvezetni a végleges szabályt. A kiegészítő dokumentumokat ezután hozzá kell igazítani.

## 1. Elsődleges szabályok

1. A napi kiadás szerkezetének egyetlen gépi forrása az `edition_schedule.py` manifestje.
2. A napi kiadás **17 tartalmi elemből és 14 aktív logikai rovatból** áll; a teljes rovatkészlet **16 logikai rovat**. A Szerkesztői jósda és az Editorial Oracle ugyanannak az egyetlen rovatnak két elnevezése.
3. Az AGORA **két tartalmi blokk**: Magyar AGORA és World AGORA. Ezek együtt **egy logikai rovatnak** számítanak.
4. A teljes publikáló, a kézi részleges publikáló, a frontend és a diagnosztika nem tarthat fenn egymástól független, kézzel beírt napi elemszámot. A kiadásépítő a Python-manifest teljes pillanatképét (metadata.edition_manifest) és a planned_item_count értéket menti a kiadásba; az Edge Functionök ezt a pillanatképet olvassák, a frontend pedig a kiadás metaadatát használja. A snapshot a dátumhoz kötött edition_schedule.py eredménye, nem második manifest.
5. Ha dokumentumok, korábbi döntések vagy implementációk ellentmondanak egymásnak, nem szabad önkényesen választani. Az eltérést fel kell venni a nyitott döntések közé, és a felhasználótól kell megkérdezni, melyik maradjon.
6. Éles adatbázis- vagy Edge Function-változtatás nem része a specifikáció létrehozásának; ilyen módosítás külön jóváhagyást igényel.

## 2. Napi kiadás manifestje

### 2.1 Állandó rovatok

| Logikai rovat / manifest-kulcs | Tartalmi elemek |
|---|---:|
| Research Frontier | 3 |
| Art of the Day | 1 |
| WHAT IF | 1 |
| VS. | 1 |
| Music of the Day | 1 |
| World Explorer | 1 |
| Language of the Day | 1 |
| CISA Daily Challenge | 1 |
| Szerkesztői jósda (Editorial Oracle) | 1 |
| **Állandó tartalmi elemek (AGORA és Closing nélkül)** | **11** |

### 2.2 Nap szerinti rotáció

A páros/páratlan nap csak a két állandó rotációs csoportot választja ki:

| Páros nap | Páratlan nap |
|---|---|
| The Thinker | Fundamentals |
| Unsolved | Battlefield |

Ettől függetlenül minden nap egyetlen rovat aktív a háromnapos rotációból:

| Ciklusnap | Rovat |
|---|---|
| 1. nap | Kapitány a hídon |
| 2. nap | Napi szörnyvadászat |
| 3. nap | Team UP |

A háromnapos sorrend dátumhoz kötött és determinisztikus: `THREE_DAY_ROTATION = ("captain_bridge", "monster_hunt", "team_up")`. Ez a három tartalomtípus egyetlen logikai rovat, a **Fantasy Challenge**; egy adott napon csak a manifest által kijelölt egyetlen típus gyűjtője fut. A Closing ettől függetlenül minden nap megjelenik.

### 2.3 Closing és új napi rovatok

- A Closing naponta egy elem: páros napon képregény, páratlan napon vicc.
- A Szerkesztői jósda (Editorial Oracle) naponta egy elem, a kiadás legvégén, közvetlenül a Closing után. A két név nem két külön rovat és nem két külön generálás.
- A World Explorer naponta egy elemet ad: földi helyszín / élőlény / exobolygó rotációban.
- A Language of the Day naponta egy elemet ad: hieroglifa / Klingon / Elf rotációban. Az Elf nyelvi példák jelenlegi kurált készlete Quenya-alapú.
- A Team UP a Kapitány a hídon és a Napi szörnyvadászat mellett a háromnapos rotáció harmadik eleme.
- A Szerkesztői jósda / Editorial Oracle a Sigastra napi Bika-horoszkópjából készülő, önállóan átdolgozott magyar tartalom. A rovat végén kizárólag diszkrét, másodlagos szöveges kredit jelenik meg: `Inspiration: Sigastra`. Nincs logó, banner, partneri blokk, promóciós szöveg vagy Sigastra API-link; más rovatok forrásmegjelenítése változatlan.
- Az API a magazin ellenőrzött GitHub Pages-címét küldi Referer fejlécben; a `SIGASTRA_REFERER` repository variable csak egyedi domain esetén írja ezt felül.

### 2.4 AGORA és számlálás

- Magyar AGORA: 1 tartalmi blokk.
- World AGORA: 1 tartalmi blokk.
- Mindkettő a jelenlegi adatmodellben a `research_frontier` adatbázis-rovatkód alatt tárolódik, tartalomtípus-metaadattal megkülönböztetve.
- A két AGORA-blokk a kiadás elején, egymás mellett jelenik meg.
- Az AGORA 2 tartalmi elem, de 1 logikai rovat.
- Összesítés: 11 napi tartalmi elem (a két AGORA-blokk és a Closing nélkül) + 2, páros/páratlan nap szerint rotáló tartalmi elem + 1, háromnapos rotációból választott tartalmi elem + 2 AGORA-blokk + 1 Closing = **17 tartalmi elem**. A napi aktív logikai rovatok száma 14; a teljes rovatkészlet 16 különböző logikai rovat. A három Fantasy Challenge-típus egy, a Szerkesztői jósda és Editorial Oracle pedig egy logikai rovatnak számít.

A gépi manifest jelenlegi kulcsai:
- `ALWAYS_COUNTS`
- `AGORA_COUNTS`
- `EVEN_COUNTS`
- `ODD_COUNTS`
- `THREE_DAY_ROTATION`
- `edition_manifest()`
- `expected_counts()`
- `expected_item_count()`

**Kanonikus számlálási invariáns:** `edition_manifest(date)["planned_item_count"] == 17`; `sum(expected_counts(date).values()) == 17`; az AGORA két adatbázissorát a logikai rovatellenőrzés egyetlen AGORA-rovatként kezeli. A `three_day_section` értéke a három rotációs rovat közül pontosan egyet aktivál; a manifest a `three_day_rotation_index` és `three_day_cycle_number` értékeket is megőrzi.

### 2.5 Dátumhoz kötött rotációk

A jelenlegi manifest determinisztikusan, kiadási dátumból választ:
- World Explorer típust: destination / life / exoplanet.
- Language of the Day témát: egyptian / klingon / elf.
- A háromnapos rotáció rovatát: captain_bridge / monster_hunt / team_up.
- A Team UP univerzumát és az azon belüli fenyegetést a Team UP-kiadások sorszáma alapján választja.
- A Closing tartalom típusát a nap párossága határozza meg; a Szerkesztői jósda minden nap a kiadás legvégén áll.

Újrafuttatáskor ugyanahhoz a dátumhoz ugyanaz a rotáció tartozik.

### 2.6 A 16 logikai rovat teljes jegyzéke

| Logikai rovat | Napi megjelenés / tartalom |
|---|---|
| AGORA | Naponta: Magyar AGORA és World AGORA (2 elem, 1 rovat) |
| Research Frontier | Naponta 3 cikk |
| Art of the Day | Naponta 1 elem |
| What If | Naponta 1 elem |
| VS | Naponta 1 elem |
| World Explorer | Naponta 1 elem; Hely / Élőlény / Exobolygó rotáció |
| Music of the Day | Naponta 1 elem |
| Language of the Day | Naponta 1 elem; Hieroglifa / Klingon / Elf rotáció |
| CISA Challenge | Naponta 1 elem |
| Closing | Naponta 1 elem; képregény vagy vicc |
| Szerkesztői jósda / Editorial Oracle | Naponta 1 elem; egyetlen rovat és generálás |
| Fantasy Challenge | Naponta 1 elem; Kapitány a hídon / Szörnyvadászat / Team UP rotáció |
| Battlefield | Kétnaponta 1 elem |
| Fundamentals | Kétnaponta 1 elem |
| The Thinker | Kétnaponta 1 elem |
| Unsolved | Kétnaponta 1 elem |

A négy kétnaponta megjelenő rovatból naponta kettő aktív. A napi aktív rovatok száma ezért 14, a teljes logikai rovatkészlet 16, a napi tartalmi elemszám pedig 17.

### 2.7 Team UP – csapatépítő kihívás

- A Team UP a háromnapos rotáció harmadik rovata; egy Team UP-tartalom kerül a napi kiadásba.
- Minden kihívás egyetlen pontosan meghatározott fikciós univerzumban és folytonosságban játszódik. A franchise-címke önmagában nem jogosít fel különálló történeti univerzumok keverésére.
- Az induló katalógus 12 univerzumot tartalmaz: Pokémon – az eredeti Kanto 151; Dragon Ball Z; Transformers Generation 1; DC Comics Prime Earth; Marvel Earth-616; Cartoon Network – Ben 10 fő folytonosság; Star Wars; Harry Potter könyv-kánon; A Gyűrűk Ura / Középfölde harmadkora; StarCraft; WarCraft / Azeroth; Star Trek Prime idővonal.
- A Cartoon Network több különálló sorozatot fog össze; a jelenlegi katalógus Ben 10-et használ, és nem keverhet más Cartoon Network-sorozatokból szereplőket ugyanabba a kihívásba.
- Az univerzumok, fenyegetések és négy küldetésfókusz a Team UP-kiadások dátumhoz kötött ciklusában determinisztikusan váltakoznak. A ciklus első éles napja 2026-12-11, az induló univerzum Pokémon. A 12 univerzum × 3 fenyegetés × 4 fókusz összesen 144 különböző kihívást ad; azonos kihívás csak 432 nap után tér vissza, így a 365 napos globális duplikációszűrés nem dobja el a következő Team UP-t.
- Minden kihívás pontosan 15 választható karaktert mutat be. A kezdeti kiegyensúlyozott készletben 1, 2, 3, 4 és 5 zsetonértékből egyaránt három karakter szerepel.
- A játékosnak pontosan 5 karaktert kell kiválasztania, összesen legfeljebb 10 zsetonért.
- A zsetonérték az adott univerzumon belül érzékelhető erőt és bevethetőséget fejezi ki; nem univerzumok közötti abszolút erőmérő.
- A küldetés fenyegetése lehet az adott univerzum főellensége, más főgonosza vagy súlyos, az adott világba illő elemi/kozmikus/technológiai katasztrófa. A fenyegetés és mind a 15 választható karakter ugyanahhoz az univerzumazonosítóhoz tartozik.
- A rovat nyitott játék: nem jelenít meg optimális csapatot, ajánlott összeállítást, győztest, rejtett válaszkulcsot vagy megoldást. A frontend csak a kiválasztott karakterek számát és a zsetonkeretet ellenőrzi; a csapat sikerességét nem értékeli ki és nem menti el.
- A kihívás előre szerkesztett, determinisztikus katalógusadatból készül; a napi gyűjtő nem használ AI-hívást, így nem fogyaszt Gemini, Cloudflare vagy Groq tokent.
- A minőségkapu ellenőrzi a 15 egyedi karaktert, az ötös zsetonszint-eloszlást, a közös univerzumazonosítót, a fenyegetés azonosságát, a 5/10 szabályt és a megoldás hiányát. Kézi helyreállítás sem kerülheti meg ezeket a játékintegritási ellenőrzéseket.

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
- az elvárt pozíciótartomány 1-től a dátumspecifikus manifest planned_item_count értékéig tart;
- az archívum mentése és a publikáció utóellenőrzése kötelező.

A kézi részleges publikáció nem helyettesíti a normál automatikus publikációt. Ha mind a 17 elem kész, a normál publikációs útvonalat kell használni.

### 3.3 E-mail-kézbesítés és archívum

- Az automatikus napi kiadás elsődleges indítása Budapest szerint 06:00, tartalék indítása 06:30. A GitHub Actions ütemezett indításai késhetnek; ezért a megfelelő napi cron-eseményből elindult futás a kiadás sikeres publikálása után ugyanazon budapesti napon később is elküldheti az e-mailt. A 06:00 előtti küldés továbbra is tiltott.
- A napi küldés idempotenciáját a kiadás kézbesítési nyugtája és a publikációs állapot védi: az ismételt cron-futás nem küldhet második e-mailt. A késői kézbesítés nem írja át a kiadás dátumát, és nem jogosít fel következő napi kiadás helyett előző napi tartalom kiküldésére.
- Külön, kifejezett emberi indítású kivétel a send-edition-email, world-shards-email-resend és world-shards-manual-partial-publish workflow; ezek nem az automatikus napi küldési útvonal részei.
- A WatchDog 06:05-től 06:55-ig tízpercenként próbálkozik (06:05, 06:15, 06:25, 06:35, 06:45, 06:55; mindkét UTC-időeltolás mellett). A késve induló, de aznapi esemény továbbra is érvényes. Ha aznap nincs időzített napi workflow-futás, vagy az időzített futás indítási/folyamat-végi hibával zárult, a WatchDog a GitHub `repository_dispatch` eseményével elindít egy dátumhoz kötött helyreállító napi futást. A helyreállítás csak az aktuális budapesti naptári napra, explicit `watchdog_recovery=true` jelöléssel engedélyezett; a napi publikációs kapu ezt ellenőrzi. A kézi `workflow_dispatch` továbbra sem jogosít éles e-mailküldésre. A helyreállító futás sikertelensége nem indít önmagát ismétlő végtelen újrapróbálkozást. A tartós napi WatchDog-kézbesítési nyugta megakadályozza a duplikált jelentést.
- Az e-mail feltétele a Supabase-ban visszaellenőrzött published státusz. A lokális archívum önmagában nem bizonyít publikációt és nem jogosít e-mailküldésre.
- A visszaállított archívum csak akkor tekinthető késznek, ha az edition státusza published; a draft archívum helyreállítási adat, nem kézbesíthető kiadás.
- A napi e-mail delivery receipt megakadályozza a duplikált kézbesítést. Az e-mail SMTP-elfogadása nem bizonyítja a végfelhasználói postaládába érkezést.

## 3.4 Nem destruktív futásszimuláció és ütemezési próbaőr

- A napi kiadás teljes termelési futtatása nélkül rendszeresen ellenőrizni kell a vezérlési útvonalat. Erre a `world_shards_dry_run.py` és a `.github/workflows/world-shards-dry-run-probe.yml` szolgál.
- A Dry Run kizárólag a dátumhoz kötött manifestet, a rovatrotációkat, a publikációs és WatchDog időzítési kapukat, valamint a napi és WatchDog workflow kötelező lépéseinek jelenlétét vizsgálja. Nem indíthat gyűjtőt, AI-szolgáltatói hívást, Supabase-írást, publikációt vagy éles kiadási e-mailt.
- A szimulációnak legalább a téli/nyári időszámítást, a 06:00-s elsődleges publikációt, a 06:30-as tartalék indítást, a késleltetett aznapi indulást, a 06:05–06:55 WatchDog-újrapróbálkozási ablakot, a dátumhoz kötött `repository_dispatch` helyreállítást, a másnapi dátum elutasítását, a 06:00 előtti tiltást és a kézi esemény kizárását kell ellenőriznie. A tartalmi regressziókban szerepeljen a 84 szavas CISA audithelyzet elfogadása, a hiányos Fundamentals/Battlefield AI-bírálat közvetlen Groq strukturált failoverje, valamint az AGORA hiányos fordításának Groq újrapróbálása és független nyelvi ellenőrzése.
- A Dry Run három egymást követő kiadási dátum manifestjét ellenőrzi, beleértve a páros/páratlan napot, a háromnapos Fantasy Challenge-rotációt, a World Explorer és Language of the Day rotációját, a 17 tartalmi elem / 14 aktív logikai rovat invariánst.
- A kézi `workflow_dispatch` teszt alapértelmezésben küldhet `[TESZT]` tárgyú diagnosztikai e-mailt a WatchDog címzettjére. A tesztlevél nem hozhat létre napi kézbesítési nyugtát, és nem számítható éles kiadási kézbesítésnek.
- A Schedule Probe Budapest szerint 06:10-kor és 06:45-kor ellenőrzi a GitHub Actions napi kiadás és WatchDog időzített futásait. Nem elég a workflow összesített sikerállapotát vizsgálni: a futásazonosítót, indulási időt, futási állapotot, jobokat, aktív/hibás/kihagyott lépéseket, valamint a napi e-mailküldési és WatchDog-jelentési lépés eredményét is meg kell őrizni.
- A napi kiadás hiányzó vagy hibás indulása, a 06:45-kor még folyamatban lévő futás, illetve a napi e-mail vagy WatchDog-jelentés kézbesítésének hiánya riasztást vált ki. A riasztás tartalmazza a futás linkjét és az azonosított hibás vagy kihagyott lépéseket.
- A GitHub Actions scheduled eseményének hiányát egy ugyanazon GitHub Actions rendszeren futó próbaőr nem tudja garantáltan jelezni, ha a GitHub egyáltalán nem indítja el a próbaőr workflow-ját sem. A kézi indítás ezért külön ellenőrzési lehetőség; a scheduled próbaőr a tényleges futási előzményeket és a késői/hibás indulást vizsgálja.
- A tesztworkflow PR-ellenőrzéskor nem küld e-mailt. Kézi indításkor csak a kifejezetten engedélyezett `[TESZT]` levelet küldi; ütemezett futáskor csak hiányzó, hibás vagy elhúzódó folyamat esetén küld riasztást.
- A JSON diagnosztikai jelentést Actions artifactként is meg kell őrizni, hogy a futás és az ellenőrzési eredmény utólag összehasonlítható legyen.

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
- Egy hír elfogadásához **pontosan egy ellenőrzött forrás** szükséges: egy azonosítható kiadó és az adott hír egy érvényes, eredeti cikk-URL-je.
- A publikált cikkben **pontosan egy hivatkozás** jelenik meg, amely ugyanarra az egy ellenőrzött forrásra mutat.
- Ha egy RSS-eseményhez több cikkjelölt tartozik, a rendszer egyetlen, legfrissebb érvényes eredeti cikkforrást választ. A további RSS-jelöltek nem jelentenek további ellenőrzendő vagy publikálandó forrást, és nem növelik az esemény rangsorolási pontszámát.
- Második forrás ellenőrzése, második URL megőrzése, többforrásos megerősítés vagy ilyen feltételhez kötött minőségkapu nem követelmény. A korábbi kétforrásos megfogalmazások érvénytelenek és törlendők.
- Ez a terméktulajdonos által 2026-12-08-án jóváhagyott végleges szabály.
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
- mind a négy vélemény személyazonosítója és eseményazonosítója egyezik a saját kiválasztott személlyel és hírrel;
- blokkonként a két vélemény tartalmilag különbözik, nem lehet azonos vagy közel azonos sablonszöveg;
- a négy provokatív kérdés egymástól különbözik, és az adott személy tényleges álláspontjához kapcsolódik;
- a VITA legalább két érdemi tartalmi elemmel reagál mindkét álláspontra; egyetlen közös szó és egy kontrasztkötőszó nem elegendő;
- helyi determinisztikus vélemény-, kérdés- vagy VITA-pótlás nem publikálható; a Gemini/Cloudflare/Groq közül bármelyik által ténylegesen előállított teljes tartalom elfogadható, ha a további kapukon átmegy;
- a nemzetközi eredeti szöveg megőrzése fordítás helyett nem fogadható el; a source_preserving_fallback nem magyar fordítás;
- a magyar és a nemzetközi hír nem lehet ugyanaz az esemény.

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

A jelenlegi AI-szolgáltatói sorrend a normál rovatfeldolgozásban:
1. Gemini elsődleges modell;
2. Gemini tartalékmodell;
3. Cloudflare Workers AI;
4. Groq.

Az AGORA külön motorral fut, de ugyanezt a sorrendet követi; ha a Gemini kvóta kimerült vagy nincs Gemini-hitelesítés, közvetlenül a Cloudflare, majd a Groq következik.

**Gemini HTTP 429 circuit breaker:**
- Bármely Gemini HTTP 429 után az adott budapesti kiadási napon mindkét Gemini-modell letiltandó; ugyanaz a kérés nem ismételhető meg a második Gemini-modellen.
- A következő szolgáltató a Cloudflare Workers AI, utána a Groq. Ez minden közvetlen Gemini-transportot használó rovatra is kötelező.
- A 429 önmagában nem bizonyít napi kvótakimerülést. A jelző különböztesse meg a rate_limited és daily_quota állapotot; a gemini_exhausted státusz csak napi kvótát egyértelműen igazoló válasz esetén legyen igaz.
- A blokkolás Budapest helyi dátumához kötött, a workflow-artifactokkal a napi újrafutások között megőrzendő; korábbi nap dátumjelzője nem tilthatja le a mai Gemini-hívásokat.
- A CISA, What If, VS, Kapitány a hídon, World Explorer és Napi szörnyvadászat közvetlen Gemini-hívásai ugyanabba a rovatonkénti telemetriába kerüljenek, mint az AGORA és a közös AI gateway hívásai.


Elvárások:
- közös AI gateway/router és szolgáltatói fallback;
- kvóták figyelése és a kvótakimerülés naplózása;
- tokenhasználat rovatonkénti és szolgáltatónkénti mérése;
- az AGORA egy logikai rovatként jelenik meg a rovatonkénti elszámolásban;
- a mért, becsült és ismeretlen tokenértékeket meg kell különböztetni;
- a sikertelen AI-hívások is diagnosztikai események;
- a tartalmi minőség elutasítása nem azonos szolgáltatói kieséssel, nem válthat ki automatikus provider-failovert.

A provider-sorrend kódforrása a `world_shards/processing_orchestrator.py`; a transport és kvótaértelmezés a `world_shards/ai_gateway.py` és `world_shards/provider_errors.py` feladata.

**Kvótadiagnosztikai szerződés:**
- A Cloudflare napi Workers AI keretkimerülését nem kizárólag HTTP 429 alapján kell felismerni. A `success=false` HTTP 200 válaszban érkező `errors[].code=4006` is napi keretkimerülést jelent.
- A napi neuronkeret kimerülését jelző szöveges hibaüzenetek szintén felismerendők.
- Az átmeneti/perces rate limit, hálózati hiba, timeout, 5xx szolgáltatói kiesés és hibás JSON nem azonos a napi kvóta kimerülésével.
- A napi kvótajelző Budapest helyi dátumához kötött és monoton: ugyanazon a napon egy korábban észlelt kimerülés nem törölhető egy későbbi sikeres próbálkozás miatt.

**Tokenmérési szerződés:**
- Minden tényleges Gemini, Cloudflare és Groq API-próbálkozás külön eseményt rögzít, beleértve a sikertelen szolgáltatói hívásokat és az újrapróbált kéréseket is. A Cloudflare hálózati retry-k és a Groq JSON-validációs retry-k külön események; ahol a szolgáltató nem ad használati adatot, a tokenmezők ismeretlenek, nem nullás tényleges fogyasztásként értelmezendők.
- Az esemény legalább kiadási dátumot, logikai rovatot, szolgáltatót, modellt, műveletet, hívásállapotot, tokenadatot vagy annak ismeretlen/becsült jelölését, valamint hiba esetén diagnosztikai részletet tartalmaz.
- Az AGORA a tokenelszámolásban egyetlen `agora` logikai rovat.
- A prompt és a generált tartalom nem kerülhet a telemetria-adatbázisba.
- Ha a Supabase-telemetria írása sikertelen, a JSONL helyi tartalék naplót a napi workflow-nak titkosítva, a többi privát kiadási artifacttal együtt meg kell őriznie; a hiányos telemetriát nem szabad teljes mérésként jelenteni.

## 6. Minőségkapuk

Minden rovat saját, elkülönített validátort vagy minőségellenőrzési útvonalat használ. Az alábbi lista a 2026-12-09-i mainre épülő Team UP-fejlesztési ág tényleges ellenőrzési szerződése; nem új termékkövetelmény.

| Rovat | Tényleges elfogadási kritérium |
|---|---|
| Research Frontier | A jelentőség mező pontosan 1 mondat; az újdonság 4–5 mondat; a kritikai kihívás legfeljebb 3 mondat; a szintézis 1 mondat. A mezők minimális tartalmi terjedelmét is ellenőrzi. |
| Art of the Day | Forráshűség, alkotói háttér, keletkezés és technika, felelős vizuális elemzés, művészettörténeti jelentőség és érdemi cikkterjedelem. |
| The Thinker | Konkrét filozófiai probléma és központi kérdés, rekonstruált érvelés, pontos álláspont, ellenérv, mai relevancia, történeti pontosság és érdemi magyar cikk. |
| Battlefield | Konkrét csata vagy hadművelet, időpont és helyszín, hadviselő felek és céljaik, katonai elemzés, kronológia és fordulópont, következmények, forráskorlátok; kitalált tény nem fogadható el. |
| Fundamentals | Egy konkrét fogalom, pontos definíció, működés, végigvezetett példa, tévhit cáfolata, alkalmazás és korlát; forrás nélküli konkrétum nem fogadható el. |
| World Explorer | Konkrét helyszín vagy entitás, érdemi leírás és forráskapcsolat. A helyszíncikk legalább 900 karakteres; az előreszerkesztett élőlény- és exobolygó-tartalom megőrzendő. |
| Unsolved | Felismerhető konkrét eset, valódi nyitott kérdés, 1–4 bekezdés és 80–200 szó. |
| Music of the Day | Ellenőrzött Apple/iTunes katalóguslink, az előadó és a szám azonosíthatósága, legalább 120 karakteres ajánló. |
| Closing – Joke / XKCD | Forrásspecifikus teljesség- és fordításellenőrzés; az általános tartalékágon legalább 20 karakteres törzsszöveg. |
| WHAT IF | Első generálás: 300–360 szó, legfeljebb 420; film- és történetazonosság. Formai eltérés esetén egy rugalmas második generálás; tartalmi review: oksági lánc, filmhűség, tartós következmény és eredetiség. |
| VS. | Első generálás: 4–6 taktikai jelenetütem, legfeljebb 220 szó; pontos karakterverziók, képességek és korlátok, nyitott kimenetel, győztes nélkül. Második generálásnál a forma és a terjedelem elengedhető, a no-winner szabály nem. |
| Kapitány a hídon | Forgatókönyv-azonosító, hajó vagy állomás megadása, az előreszerkesztett tartalom változatlansága. |
| Napi szörnyvadászat | Első generálás: 90–130 szó; helyes napi lénytípus, eredeti bestiáriumi történet és spoilermentesség. Második generálásnál a terjedelem és a tagolás elengedhető, a játékszabályok kiszivárogtatása nem. |
| Team UP | Pontosan 15 egyedi karakter; mind azonos univerzumból; 1–5 zseton, szintenként három karakter; az ellenfél/fenyegetés ugyanabból az univerzumból; 5 fős csapat és 10 zsetonos keret; nincs megoldás vagy ajánlott győztes csapat. |
| Language of the Day | Előzetesen ellenőrzött rekord, nyelvazonosító és írásrendszer-kép; a tartalom változatlan megőrzése. |
| CISA Daily Challenge | Független válaszkulcs-ellenőrzés, négy egyedi válasz, helyes domain és téma, egyező megjelenített válasz és magyarázat; a kérdés változatlan megőrzése. |
| AGORA | Külön determinisztikus szerkesztői kapu, független szemantikai bírálat és offline exportkapu; nem a Research Frontier általános validátora. |

### 6.1 AI-alapú szerkesztői review severity

A közös severity-normalizálás ötfokozatú:

- NON (régi review-kban: NONE): elfogadás.
- MINOR: elfogadás; nem indít javítást.
- MID: elfogadás; a kisebb tartalmi egyenetlenség nem blokkolhatja a kiadást.
- HIGH (régi review-kban: MAJOR): súlyos, érdemi tartalmi kifogás; célzott javítás szükséges.
- CRITICAL: súlyos ténybeli, logikai vagy rovat-specifikus szabálysértés; célzott javítás szükséges.
- A nem-AGORA AI-generált rovatok legfeljebb két teljes szerkesztői feldolgozási kört kapnak. Mindkét körben lefut a rovat első generálása, a rovat saját minőségkapuja és – ahol a rovat saját helyreállítási ága ezt támogatja – a második, lazább generálás.
- Ha az első teljes kör végén a rovat még mindig HIGH/CRITICAL hibával elutasított, egyszer újraindul a teljes rovatfolyamat: új első generálás, majd szükség esetén új második generálás. Ez legfeljebb négy tartalomgenerálást jelenthet; a szolgáltatói technikai fallback hívások ezen felüliek és külön telemetriázandók.
- A második teljes kör után is HIGH vagy CRITICAL maradó tartalom blokkolja az adott rovatot.
- A NON besorolás és bármely false kritérium közötti ellentmondás biztonsági okból HIGH-ként kezelendő.
- A régi MAJOR érték HIGH-ként marad blokkoló; a régi NONE NON-ként kompatibilisen elfogadható.
- A tartalmi minőségkapu elutasítása nem szolgáltatói hiba, ezért ugyanazon teljes körön belül nem indít automatikus provider-failovert. A következő teljes szerkesztői kör külön, azonos provider-sorrenddel indul.
- Az AGORA külön, szigorú szerkesztői útvonala nem kapja meg ezt az általános kétkörös retry-t.

### 6.2 WatchDog-esemény és helyreállítás

- A minőségkapu eredménye géppel olvasható WatchDog-eseményként naplózandó.
- A kapu eredményét és a próbálkozás sorszámát meg kell őrizni; hiányzó telemetria nem jelent automatikus sikeres ellenőrzést.
- A kapu hibája és az AI-provider technikai hibája külön kategória.
- Egy rovat helyreállítása nem írhatja felül a többi, már elfogadott rovatot.
- Az AGORA determinisztikus szerkesztői és szemantikai kapuja külön eseményt naplóz; a kiadásba ténylegesen bekerülő két rekordot az offline exportkapu is ellenőrzi.

### 6.3 Rugalmas második generálás és két teljes helyreállítási kör

- Az első generálás minden rovatnál a saját eredeti promptját és első körös formai céljait követi.
- A második generálásnál a stilisztikai és szerkezeti elvárások megnyílnak: a kötött szószám, bekezdésszám, alcímek, tagolás és pontos sorrend önmagukban nem blokkolhatnak.
- A lazítás nem érinti a tartalmi minimumot: forrás- és entitásazonosság, ténybeli pontosság, logikai koherencia, kötelező mezők, játékmechanikai korlátok, válaszkulcsok és biztonsági szabályok továbbra is kötelezők.
- A második generálás a formai eltérés vagy HIGH/CRITICAL tartalmi review után indulhat. A második generálás után a rovat saját minőségkapuja és – ahol van – tartalmi review ismét lefut.
- NON/MINOR/MID elfogadott. HIGH/CRITICAL blokkolja az aktuális teljes kört.
- Ha az első teljes kör elbukik, a rovat egyszer újraindul az elejétől: új első generálás, saját ellenőrzések, majd szükség esetén új második generálás. Második teljes kör után nincs harmadik kör.
- Ez legfeljebb négy rovatgenerálást jelenthet (első kör első/második + második kör első/második). A provider technikai retry-k különállóak, és a tokenmérésben külön események.
- A már elfogadott más rovatokhoz nem nyúlhatunk; a retry kizárólag az aktuálisan hibás rovat tartalmát érintheti.
- WHAT IF: hihető fordulat és oksági lánc; VS.: pontos karakterverziók, képességek és korlátok, győztes nélküli lezárás; Monster Hunt: napi lénytípus és játékmeneti spoiler kizárása.
- Fundamentals, Battlefield, The Thinker és Art of the Day célzott javító promptjai a második generálásban kifejezetten elengedik a pusztán stilisztikai/tagolási kötöttségeket.
- Unsolved esetén a második generálásban a hossz és bekezdésszám lazítható, de a konkrét eset felismerhetősége és a valódi nyitott kérdés kötelező marad.
- AGORA külön, szigorú feldolgozási útvonal, nem része az általános kétkörös retry-nak. Az előreszerkesztett rekordokat (pl. Team UP, Language of the Day, CISA) nem szabad AI-val újraíratni vagy tartalmi szerződésüket lazítani.

### 6.4 Tesztlefedettség – mainen igazolt állapot

A main audit-alapcommitján (9af4f22a1b2e77ffdf6c655faa26ab27aefaee08) a WORLD SHARDS - Reliability Regression Tests workflow 2026-12-09-i push futása sikeres volt: GitHub Actions run 48318575467, 57/57 lépés sikeres. A Rating Tests run 48318575397, 10/10 lépés sikeres.

A Reliability Regression Tests külön lépésben lefuttatta többek között:
- napi publikációs és 06:05 WatchDog-szerződés tesztjei;
- Gemini / Cloudflare / Groq közös failover és Gemini 429 circuit breaker;
- Cloudflare napi kvótadiagnosztika és publikációs idempotencia;
- rovatonkénti AI-token telemetria és Groq kliens;
- AGORA forrásválasztás, egyforrásos export, szemantikai QA és offline export QA;
- manifest, napi tanulási rovatok, Team UP, Monster Hunt, VS, Kapitány a hídon, WHAT IF, World Explorer és Music;
- publikációbiztonság, kézi részleges publikáció, archívum-visszaállítás, e-mail és titkosítás;
- frontend JavaScript szintaxis és Supabase Edge Function TypeScript-ellenőrzés.

**Fontos korlát:** a sikeres regressziós teszt nem bizonyítja az ütemezett 06:00-s e-mail vagy a 06:05-ös WatchDog tényleges kézbesítését. A publication_timing.py GitHub Actions kimeneti sorainak hibás escape-elését a PR #73 javította; a PR #75 a napi workflow tényleges óratartományos cronját is kezeli. Mindkét PR mainre került, a PR #75 WatchDog ellenőrzése és 58/58 Reliability Regression Tests futása sikeres. A 06:00/06:05 működés tényleges kézbesítése csak az első valódi ütemezett futás után minősíthető élesben igazoltnak.

A handler-regiszter tesztje a regiszterben való jelenlétet és a validációs szerződést ellenőrzi, nem önálló feldolgozási útvonalat. A PR #73 külön regressziós tesztet ad a builder AGORA/Research Frontier logikai számlálásához; a PR #75 pedig a WatchDog per-rovat diagnosztikáját és a tényleges napi cron parserét egészíti ki. A world_shards/section_processors.py jelenlegi kompatibilitási adaptere továbbra is a legacy edition_processor.py feldolgozót hívja; a rovatfeldolgozók teljes moduláris szétválasztása **nincs kész**.
## 7. WatchDog és napi működés

### 7.1 Éjszakai generálás és publikáció

- A napi workflow: .github/workflows/world-shards-daily.yml; a WatchDog workflow: .github/workflows/world-shards-matrix-watchdog.yml.
- A napi workflow óránként induló cronpróbálkozásai UTC szerint 0 22-23,0-5 * * * ütemezésűek. A budapesti dátumkapu a téli időszámítás szerinti előző napi 23:00-s eseményt kihagyja. Nyári időszámításkor az óránkénti cron egy 07:00 Budapest szerinti felzárkózó futást is elérhet.
- A kiadás dátuma és rotációja mindig az edition_schedule.py Budapest-időzónás manifestjéből származik. A napi workflow a visszaállított archívumot, a Supabase-állapotot és a szakasz-checkpointokat ellenőrzi; a már elkészült rovatokat nem generálja újra.
- A gyűjtés és feldolgozás a napi workflow óránkénti újrafutásaiban folytatható. A kiadásépítő a dátumspecifikus manifestet menti a shard_editions.metadata.edition_manifest mezőbe.
- A publikáló a manifest szerinti hiányzó **logikai rovatokat** számolja. Legfeljebb 3 hibás rovat mellett részleges publikáció lehetséges; 4 vagy több blokkol. Az AGORA két blokkja egy logikai rovat.
- Az online Supabase-publikáció és az e-mail-kézbesítés két külön művelet. A publikációs lépés az óránkénti futásban történik; a 06:00-s kapu az e-mailt korlátozza, nem az előkészítést vagy a helyreállítást.

### 7.2 E-mail-kézbesítés – 06:00 Budapest

- E-mailt kizárólag a schedule esemény indíthat; workflow_dispatch és push esemény nem.
- A publication_timing.py publication a tényleges napi workflow 0 22-23,0-5 * * * óratartományos cronját is értelmezi, a téli/nyári UTC-eltolást figyelembe véve a Budapest szerinti 06:00-s futást fogadja el, legfeljebb 06:05-ig tartó indítási türelmi ablakkal.
- Az e-mail csak akkor indulhat, ha a Supabase-ban a kiadás published állapota igazolt, vagy olyan visszaállított archívum áll rendelkezésre, amelynek publikált státuszát a Supabase korábban igazolta. A puszta archive_ready vagy draft archívum nem kézbesítési jogosultság.
- A kézbesítés idempotenciáját a napi delivery receipt védi. A régi vagy draft archívum nem blokkolhatja a Supabase-ból történő visszaolvasást. A teljes napi kiadás e-mailjét kizárólag a daily workflow küldheti; a kézi helyreállítási workflow csak a ténylegesen helyreállított egyetlen rovat külön e-mailjét küldheti.
- Ha a 06:00-s kapu nem teljesül, az adott futás nem küld e-mailt. A későbbi óránkénti helyreállítás továbbra is dolgozhat az online kiadáson, de a 06:00–06:05 e-mailablak után nem indíthat késői napi e-mailt.
- **Éles bizonyítéki korlát:** a teljes audit a publication_timing.py kimeneti sorainak hibás escape-elését azonosította. A PR #73 javítása mainre került; a PR #75 a napi cron óratartományát is helyesen feldolgozza. A két javítás CI-ben sikeres, de az első valódi időzített futás előtt a 06:00-s e-mailkapu és a 06:05-ös WatchDog-kézbesítés még nem tekinthető élesben igazoltnak.

### 7.3 WatchDog – 06:05 Budapest

- A WatchDog napi jelentésének cron célidőpontja 06:05 Budapest: nyári időszámításkor 04:05 UTC, téli időszámításkor 05:05 UTC.
- A workflow-ban nincs workflow_run trigger, nincs 06:15-ös második jelentési időpont; az éjszakai workflow befejezése önmagában nem küldhet és nem használhat el napi WatchDog-nyugtát.
- A jelentés a napi workflow legfrissebb releváns futását vizsgálja, annak aktuális állapotával együtt. Ha a napi futás 06:05-kor még folyamatban van, ezt tényszerűen jelenti, nem állítja automatikusan sikertelennek. A GitHub runner késői indulása esetén ugyanaz a 06:05-ös schedule esemény 06:05–06:15 között fogadható el; ez türelmi ablak, nem külön 06:15-ös cron vagy második jelentés.
- A napi WatchDog-jelentés saját, dátumhoz kötött GitHub Actions artifact-nyugtát használ a duplikált levélküldés megakadályozására. A kézi [TESZT] küldés nem fogyaszthatja el a napi nyugtát.
- A kiadás e-mailjének sikeressége nem helyettesíti a WatchDog-jelentést; a két levél külön feladat.
- A GitHub Actions cron célidőpont, nem valós idejű garancia: a tényleges runner-indulás késhet. A kapu a megfelelő cron-eseményt, Budapest-időzónát és a 06:05–06:15 közötti indulási türelmi ablakot ellenőrzi; a tényleges 06:05 körüli kézbesítést csak éles futás és nyugta bizonyítja.

### 7.4 Diagnosztika és AI-kvóták

- A WatchDog a publikációs állapotot, hiányzó rovatokat, minőségkapukat, provider-hívásokat, kvótajelzőket és e-mail-kézbesítést együtt vizsgálja.
- Külön kell választania a napi kvótakimerülést, perces rate limitet, hálózati időtúllépést/503-as kiesést, hibás modellválasztást és érvénytelen JSON-választ.
- A tokenelszámolás provider, modell, logikai rovat és művelet szerint történik; a mért, becsült és ismeretlen fogyasztás különbözik. A WatchDognak rovat × provider bontásban kell megjelenítenie a Gemini, Cloudflare és Groq token/hívásszámokat; minden aktív rovatnál a quality-gate státuszt is mutatnia kell (átment / elbukott / nem mérhető / nem futott). A második szerkesztői köröket, provider failovert és degraded fallbacket külön kell jeleznie, és kiadásrekord hiányában is fel kell sorolnia a manifest szerinti nem igazolt rovatokat. A prompt és a generált szöveg nem kerülhet a telemetria-adatbázisba.
- A szolgáltató által nem lekérdezhető fennmaradó kvóta nem becsülhető. A napi AI-keret felhasználását a World Shards összes azonos napi workflow-jával együtt kell értelmezni.
- Ha a Supabase-telemetria hiányos, a WatchDog a workflow-naplókból részleges adatot állíthat vissza, de ezt részlegesként kell megjelölnie.
- A WatchDog nem alakítható át repo-független monitorrá; a felhasználó workflow-alapú jelzést kért.
## 8. Frontend és adatmodell

- A frontend a publikált kiadásokat és azok tételeit jeleníti meg.
- Az AGORA két blokkja a kiadás elején, két hasábban jelenik meg.
- A kézi rovat-helyreállítás a hibás rovatra korlátozódik; a kész rovatokat meg kell őrizni.
- A felhasználó által elfogadott helyreállítási modellben legfeljebb 3 hibás rovat esetén a napi kiadás publikálható; 4 vagy több esetén nem.
- A rovatok és az AGORA aktuális adatbázis-kódolása a tényleges Supabase-sémához kötött; sémaátalakítás csak külön audit és jóváhagyás után történhet. Az új kiadások shard_editions.metadata.edition_manifest mezője az edition_schedule.py pontos dátumspecifikus pillanatképét őrzi; az Edge Functionök ezt olvassák, így nem tarthatnak fenn külön rovat- vagy elemszám-manifestet.
- A jelenlegi frontendből indítható kézi napi indítási és rovat-helyreállítási hozzáférési modell marad érvényben; a terméktulajdonos nem kér további hitelesítési réteget. A manual-edition-dispatch, manual-section-recovery és manual-partial-publish Edge Functionök verify_jwt = false beállítással futnak; a szerveroldali GitHub- és Supabase-kulcsok kizárólag Edge Function secretként használhatók. A publikus Edge Function-végpontok adatbázis-módosítását vagy hozzáférési modelljének átállítását ez a specifikáció nem engedélyezi.

## 9. Bizonyítékforrások és végrehajtási hierarchia

A specifikáció fenntartása során minden lényeges állítást az alábbiakhoz kell kötni:
1. Felhasználó által jóváhagyott aktuális termékszabály.
2. Aktuális `main` implementáció (fájl, függvény, teszt).
3. Aktuális workflow-definíció és futási bizonyíték.
4. Éles Supabase-séma/Edge Function tényleges állapota.

Régi tervdokumentum nem tekinthető önmagában aktuális termékszabálynak. A 2026-12-06-i World Shards 2.0 architekturális audit releváns, időtálló megállapításait és biztonsági elveit a 12–13. fejezet foglalja össze. A régi, párhuzamos tervfájl a tartalom átvezetése után eltávolításra kerül; a jelen specifikáció marad az egyetlen normatív dokumentum.

## 10. Nyitott döntések / ütközések

| Azonosító | Ütközés vagy hiányzó bizonyíték | Állapot |
|---|---|---|
| DEC-001 | A régi 2.0 terv 20/20-as célt és kizárólag teljes publikációt írt elő, szemben a jóváhagyott 17 elemű manifesttel és a legfeljebb 3 hibás logikai rovat melletti publikálhatósággal. | **Lezárva 2026-12-08:** a 17 elemű manifest és a legfeljebb 3 hibás logikai rovat melletti publikáció az irányadó. A régi terv releváns audit- és biztonsági tartalma átvezetve a 12–13. fejezetbe; a párhuzamos régi fájl eltávolítandó. |
| DEC-002 | Az AGORA szereplőszámának értelmezése: két személy hírenként vagy két személy összesen. | **Lezárva:** két személy a Magyar AGORÁBAN és két személy a World AGORÁBAN; mind a négyen önálló véleményt adnak, majd mindkét pár külön vitát folytat egymással. |
| DEC-003 | A 2026-12-06-i architekturális audit adatbázis-, workflow-, rovatfeldolgozási és minőségkapu-megállapításainak aktuális érvényessége. | **Lezárva a dokumentumkezelés szintjén 2026-12-08:** a történeti megállapítások és a biztonsági korlátok átvezetve a 12–13. fejezetbe. A megállapítások implementációs tényként csak friss main-/workflow-/Supabase-ellenőrzés után használhatók; ez a döntés nem engedélyez adatbázis-módosítást vagy teljes architekturális átépítést. |
| DEC-004 | AGORA forráskövetelmény: az ellenőrzött és publikált hivatkozások darabszáma. | **Lezárva 2026-12-08:** hírenként pontosan egy ellenőrzött kiadó és egy eredeti cikk-URL szükséges; a cikkben pontosan ennek az egy forrásnak a hivatkozása jelenik meg. Második forrás nem követelmény. |
| DEC-005 | AGORA szemantikai bírálat hiánya szolgáltatói kvótakimerülés vagy elérhetetlenség miatt. | **Lezárva 2026-12-08 (B opció):** ha a determinisztikus QA sikeres, a kiadás publikálható; a szemantikai bírálat `unknown` állapotként naplózandó, és nem jelenhet meg sikeres bírálatként. Ha a bírálat lefut és elutasít (`approved=false`), az továbbra is blokkol. |
| DEC-006 | A Team UP rovat szabályai és háromnapos rotációja. | **Lezárva 2026-12-09:** a Kapitány a hídon → Napi szörnyvadászat → Team UP háromnapos ciklus érvényes; 15 karakterből pontosan 5 választható legfeljebb 10 zsetonért; a fenyegetés és minden választható karakter ugyanabból a megadott univerzumból származik; a rovat nem ad megoldást. |
| DEC-007 | A korábbi éles kiadások 19/20 elemű manifest-pillanatképei és a jelenlegi 17 elemű gépi manifest közötti eltérés. | **Lezárva 2026-12-09:** a jelenlegi termékszerződés 17 tartalmi elem; a korábbi kiadások dátumhoz kötött snapshotjai történeti bizonyítékok, utólag nem írhatók át. |
| DEC-008 | A 06:00 e-mail- és 06:05 WatchDog-kapu GITHUB_OUTPUT sorainak hibás escape-elése. | **Merged PR #73, CI sikeres:** a valódi sortörés, a kézi full-email kiskapu megszüntetése és a regressziós tesztek készen vannak; az éles időzítési működés az első ütemezett futás után igazolható. |
| DEC-009 | A 2026-12-09-i régi futás AI-telemetriája 7 Groq-hívást unclassified rovatkóddal rögzített (8 880 token). | **Kódszinten javítva:** a régi futás ac2cebb commiton futott, amelyben az érintett gyűjtők még nem állítottak usage contextet. A jelenlegi mainben a CISA, WHAT IF, VS és Monster Hunt gyűjtők már beállítják; a következő éles futás telemetriájával kell igazolni. |
| DEC-010 | A production Supabase migrációs napló 7 bejegyzést tartalmaz, miközben a repository supabase/migrations/ mappájában 2 fájl található. | **Nyitott:** migrációs forrásigazság- és reprodukálhatósági audit szükséges; visszamenőleges vagy kitalált migráció nem készülhet. |
| DEC-011 | A WatchDog nem mutatta a provider-tokeneket rovat × provider bontásban, és kiadásrekord hiányában nem sorolta fel a teljes aktív manifestet. | **Merged PR #75, CI sikeres:** per-rovat provider-mátrix, minden aktív rovat quality státusza, második kör/provider failover táblázat és no-edition missing lista. Az első éles 06:05 riport még hátravan. |
| DEC-012 | A 06:00 publikációs kapu cron parserének egész órát váró logikája nem tudta értelmezni a napi workflow tényleges 22-23,0-5 óratartományát. | **Merged PR #75, CI sikeres:** cron lista/tartomány parser és regressziós teszt a valós napi cronra téli és nyári időszámítás mellett. Az első éles 06:00 futás még hátravan. |
| DEC-013 | A GitHub Actions elhagyhatja vagy késleltetheti az időzített napi indítást; a korábbi WatchDog csak jelezte a hiányt, nem állította helyre. | **Javasolt megoldás PR-ágon:** a WatchDog ismételt, 06:05–06:55 közötti időzítése és aznapi, dátumhoz kötött `repository_dispatch` helyreállítása. Csak az Actions API által elfogadott kérést jelenti elfogadottnak; a tényleges indulást külön futásazonosítóval kell igazolni. Nincs külső scheduler és nincs production DB/Edge Function módosítás. CI és első éles futás még szükséges. |
| DEC-014 | A 2026-12-09-i éles futás négy logikai rovatnál állt meg: CISA, Fundamentals, Battlefield és AGORA. | A jelenlegi `main` kódban a CISA prompt és szóhatár összehangolt (60–120 szavas helyzet, 80–140 szavas indoklás; 84 szavas regressziós teszt), a Fundamentals és Battlefield hiányos első AI-bírálat esetén strukturált Groq failovert használ, az AGORA pedig hiányos fordításnál Groq fordítást és független nyelvi/tényhűségi ellenőrzést próbál. Ezeket a meglévő regressziós tesztek lefedik. A kódjavítások CI-ben igazoltak; az éles providerlánc következő napi futásának eredménye még szükséges. |

## 11. Karbantartási szabály

- Ezt a fájlt kell frissíteni minden jóváhagyott termékszabály-változáskor.
- Új követelmény nem kerülhet külön, párhuzamos „current spec” dokumentumba.
- A történeti auditból átvett megállapításokat dátummal és bizonyossági szinttel kell jelölni; nem írhatják felül a jóváhagyott termékszabályokat.
- A teljes audit minden megállapítása hivatkozzon erre a specifikációra és az azt bizonyító konkrét implementációra.


## 12. Korábbi architekturális audit – átvezetett, történeti megállapítások

**Forrás:** a 2026-12-06-i World Shards 2.0 architekturális audit.  
**Státusz:** történeti audit-pillanatkép, nem aktuális állapotigazolás. Az alábbi számszerű és implementációs tényeket minden fejlesztési döntés előtt a jelenlegi `main`, workflow-fájlok és élő Supabase-projekt alapján újra kell ellenőrizni.

### 12.1 Rendszerszintű megállapítások

Az audit a rendszer fő kockázatát nem egyetlen rovat algoritmusában, hanem a felelősségi határok összecsúszásában azonosította: a gyűjtés, kiválasztás, AI-generálás, minőségellenőrzés, állapotkezelés, kiadás-összeállítás és publikáció több nagy modul és workflow között oszlik meg.

A 2026-12-06-i kódbázis-pillanatképben:
- az `edition_processor.py` és az `edition_builder.py` nagy, több felelősséget hordozó központi modulok voltak;
- a feldolgozó a provider-hívásokat, promptépítést, JSON-normalizálást, rovat-reviewereket, retry/timeout kezelést, adatbázis-állapotot és kiadásszintű vezérlést is kezelte;
- a builder a jelöltgyűjtés, kiválasztás, rovatösszetétel, draft-helyreállítás és kiadási pozíciók kezelésében is részt vett;
- a frontend több olvasói és szerkesztési folyamatot egy nagy `frontend/app.js` fájlban kezelt;
- a workflow-k között napi, collector-, helyreállító, AGORA-, kézi publikációs és tesztcélú útvonalak éltek egymás mellett.

Ezek történeti megállapítások: önmagukban nem bizonyítják, hogy a jelenlegi `main`-ben ugyanez az állapot áll fenn.

### 12.2 Adatbázis- és biztonsági kockázatok

A korábbi audit 18 publikus Supabase-táblát és mindegyiknél bekapcsolt RLS-t rögzített. Két adatdomén élt együtt: a régi SYNAPSE kutatási modell és a WORLD SHARDS `shard_*` táblái.

Az audit migrációs forrásigazság-kockázatot jelzett: a repository migrációs története nem adott egyértelmű, teljesen reprodukálható leírást az élő adatbázis minden objektumáról. A jelentés emellett policy nélküli RLS-táblákat, anon szerepkörből elérhető SECURITY DEFINER RPC-ket, trigger search_path figyelmeztetést, index- és RLS-teljesítményjelzéseket említett. Ezek pontos darabszámai a 2026-12-06-i audit állapotát tükrözik, nem tekinthetők a jelenlegi adatbázis ellenőrzésének.

**Biztonsági korlátok:**
- Éles adatbázis-séma vagy adat módosítása előtt teljes séma- és adatleltár, mentés, visszaállítási terv és külön jóváhagyás szükséges.
- RLS-, policy-, RPC- vagy SECURITY DEFINER-változtatás nem végezhető vakon; a frontend publikus funkcióinak hozzáférési szerződését meg kell őrizni vagy külön migrálni.
- Új migrációs alapvonal csak az élő séma teljes auditja és staging-visszaállítási próba után készülhet.
- Az adatbázis-optimalizálás nem keverhető össze a rovatminőségi vagy napi publikációs javításokkal.

### 12.3 Tartósan érvényes modulhatárok – célként, nem jóváhagyott átépítésként

A korábbi tervből az alábbi felelősségi határok maradnak hasznos architekturális irányelvek. Ezek nem jelentenek automatikus engedélyt új orchestrator, adatmodell, worker-rendszer vagy workflow bevezetésére:

1. **Orchestrator:** napi futás azonosítása, határidő, stage-ek vezénylése és idempotencia; ne tartalmazzon rovat-specifikus tartalomgenerálást.
2. **Collector adapters:** forrásadatok lekérése és normalizálása; ne publikáljanak és ne küldjenek e-mailt.
3. **Edition planner:** a dátumspecifikus manifestből határozza meg a napi rovatokat, darabszámokat és pozíciókat.
4. **Section workers:** rovat-specifikus feldolgozás, saját minőségkapu és célzott újrafuttathatóság; egy rovat újraindítása ne indítsa újra a többit.
5. **AI gateway:** egységes provider-hozzáférés, kvóta-/hibakategóriák, timeout és tokenmérés; a tartalmi elutasítás nem provider-kiesés.
6. **Quality engine:** közös infrastruktúra mellett rovatonként elkülönített kritériumok; az AGORA külön, szigorú szerződést tart meg.
7. **Edition assembler és publisher:** a kész rovatokból, a manifest és a jóváhagyott publikációs szabályok szerint állítsák össze és publikálják a kiadást.
8. **Delivery and archive:** publikációhoz kötött, idempotens kézbesítés és visszaállítható archívum.
9. **Read API / frontend:** a publikált tartalom olvasási és interakciós felülete; titkos kulcs kizárólag szerveroldalon marad.
10. **Observability:** rovat-, stage-, provider- és kiadásszintű korreláció, valamint mérhető minőségkapu- és hibakimenetek.

A fenti felosztás architekturális irányelv, nem kötelező fájl-/táblanévlista. A jelenlegi kód és adatbázis auditja dönti el, hogy mely határok léteznek már, és melyek kialakítása indokolt.

### 12.4 A 2026-12-08-i aktuális modulhatár-audit

Az aktuális `main` ellenőrzése alapján a provider-orchestration már külön `world_shards/processing_orchestrator.py` modulban van, az AI HTTP-szállítás a `world_shards/ai_gateway.py` modulban, a rovat-specifikus handler-regiszter pedig a `world_shards/section_processors.py` fájlban található.

Fontos korlátozás: a `section_processors.process_section()` jelenlegi implementációja minden ismert rovatnál a befecskendezett legacy feldolgozót hívja. A `world_shards/section_handlers/` alatti modulok egy része önálló validációs/QA-szerződést tartalmaz, de ezek még nem alkotnak teljes, önálló rovatfeldolgozókat, és nem mindegyik van bekötve a tényleges feldolgozási útvonalba. A rovatfeldolgozók teljes szétválasztása ezért **nincs befejezve**.

A további modularizáció csak viselkedésmegőrző, rovatonkénti átállással végezhető. Minden egyes handler bekötése előtt azonosítani kell a régi promptot, adatbázis-írásokat, minőségkaput, retry-szerződést és kimeneti mezőket; a már működő tartalmi útvonalat nem szabad egy üres vagy csak QA-függvényt tartalmazó handlerrel felváltani.

## 13. Biztonságos evolúció és elfogadási elvek

A korábbi 2.0 tervből az alábbi, a jelenlegi termékszabályokkal összeegyeztethető elvek maradnak érvényben:

### 13.1 Fokozatos átalakítás

- Nem készülhet „big bang” csere vagy új, üres termék a működő napi kiadás helyett.
- A működő tartalmi logika, AGORA, frontend, adatbázis-adatok, szavazatok, értékelések és kiadási archívum megőrzendő.
- A jelenlegi éles útvonal marad az egyetlen publikációs forrás, amíg az alternatív útvonal nem bizonyította a kompatibilitást.
- A refaktor elsődleges célja a felelősségek szétválasztása viselkedésváltozás nélkül.
- A régi workflow-k vagy helyreállító ágak csak függőségi leltár és bizonyított kiváltás után vezethetők ki.
- A watchdog működése nem romolhat, és nem válhat repo-független monitorrá.

### 13.2 Viselkedés- és adatmegőrzés

- A kész rovat újrapróbáláskor nem generálódhat újra pusztán azért, mert egy másik rovat hibázott.
- Egy rovat helyreállítása nem írhatja felül a többi elfogadott rovatot.
- A feldolgozásoknak lehetőség szerint idempotensnek és célzottan újrafuttathatónak kell lenniük.
- A publikáció és e-mail-kézbesítés duplikációját meg kell akadályozni.
- Az archívum, az adatbázis és az esetleges tartalék tárolás közötti hitelességi és visszaállítási szabályokat explicit módon kell kezelni.

### 13.3 A jelenlegi kiadásra érvényes elfogadási alap

A korábbi terv 20/20-as és kizárólag teljes publikációs feltételei **nem érvényesek**, azokat a jóváhagyott jelenlegi specifikáció váltja fel.

Az irányadó feltételek:
- a napi elvárt elemszámot és pozíciókat kizárólag a dátumspecifikus manifest határozza meg: jelenleg 17 tartalmi elem;
- a hibákat logikai rovatonként kell számolni, az AGORA két blokkja egy logikai rovat;
- legfeljebb 3 hibás logikai rovat esetén a jóváhagyott szabályok szerint a kiadás publikálható; 4 vagy több hibás rovat blokkol;
- a kézi részleges vészpublikációra a 3.2. fejezet külön, szigorú feltételei vonatkoznak;
- a minőségkapuk, a rovat-helyreállítás és a már elfogadott tartalmak megőrzése a 6. és 8. fejezet szerint működik;
- AGORA-ra a 4. fejezet szigorúbb, külön szabályai érvényesek.

### 13.4 Átépítési szakaszok – változtatási engedély nélkül

Egy későbbi, külön jóváhagyott architekturális munkacsomag a következő sorrendet vizsgálhatja:
1. aktuális repository-, workflow- és Supabase-biztonsági snapshot;
2. workflow-triggerek, függőségek és egyszeri helyreállító folyamatok leltára;
3. a központi processor/builder felelősségi és függőségi térképe;
4. viselkedésváltozás nélküli modulhatárok és adapterek;
5. rovatonkénti, idempotens feldolgozási szerződések;
6. orchestrator- és workflow-egyszerűsítés, a watchdog megőrzésével;
7. adatbázis-migráció csak staging-visszaállítási próba után;
8. frontend-szolgáltatásréteg csak a publikus adat- és interakciós szerződések megőrzésével;
9. párhuzamos próba, hibainjektálás, helyreállítási és e-mail-idempotencia ellenőrzés;
10. éles átállás csak külön jóváhagyás és visszaállítási terv birtokában.

Ez a lista nem jelenti azt, hogy az átépítés most automatikusan elindul. Minden szakasz külön, bizonyítékokra épülő döntést és szükség esetén külön felhasználói jóváhagyást igényel.

## 14. 2026-12-08-i rendszerellenőrzés és javítási csomag

**Audit alap:** `main` commit `3014b089545ae3fdf3849ed0fb670709c0d4cd8b`; a Supabase-projektet olvasási módban vizsgáltuk. Ez a fejezet az audit pillanatképét és a kapcsolódó javítási szerződést rögzíti; nem állítja, hogy a PR-ben készülő módosítások már élesítve vagy a production adatbázisra alkalmazva lettek.

### 14.1 Igazolt pillanatkép

- A `2026-12-08` napi kiadás a Supabase-ban `published` állapotú, a manifest szerinti 17 tartalmi elemmel; a `missing_sections` üres. A CISA Daily Challenge kézi rovat-helyreállítási eseménnyel fejeződött be, tehát a publikáció sikeres, de az aznapi teljes automatikus feldolgozás nem igazolt.
- A publikus sémában 19 tábla RLS-e be volt kapcsolva. A Supabase Advisor három SECURITY DEFINER függvényre és egy változtatható `search_path` figyelmeztetésre hívta fel a figyelmet; ezek célzott felülvizsgálatot igényelnek, nem automatikus módosítást.
- A napi AI-tokenmérési tábla már létezett, de a 2026-12-08-i kiadás és rovat-helyreállítás után lett használatba véve; ezért az adott napi tokenelszámolás hiányos, és nem tekinthető a mérés éles sikerbizonyítékának.
- A Gemini kvótakimerülését a korábbi napok adatbázisrekordjai igazolták. Cloudflare esetében a `4006` hibakód és a napi 10 000 neuronkeret elfogyásának tényleges hibaformája olyan válaszban is érkezhet, amelyet a régi implementáció nem jelölt napi kvótakimerülésként.
- A 2026-12-08-i kiadás SMTP/inbox-kézbesítése és a frontend kézi indítási végpont tényleges sikeres futása nem volt ezzel az auditkörrel igazolva.

### 14.2 Javítandó hibák és elfogadási feltételek

1. Cloudflare napi kvótadiagnosztika: a `4006` kódot HTTP 200 / `success=false` esetén is fel kell ismerni, napi jelzőt kell menteni, és a következő rovatpróbálkozásokból ki kell hagyni a szolgáltatót. Ugyanez a felismerés kötelező az AGORA külön Gemini-motorjában is.
2. Publikált kiadás idempotenciája: az `edition_builder.py` `GITHUB_OUTPUT` értékének valódi sortöréssel kell végződnie, hogy a napi workflow `already_published == 'true'` feltétele determinisztikusan működjön.
3. Tokenmérés: a következő teljes napi futásban ellenőrizni kell, hogy Gemini, Cloudflare és Groq eseményei szolgáltató és logikai rovat szerint megjelennek-e, az AGORA `agora` rovatkóddal, a becsült/mért/ismeretlen tokenértékek megkülönböztetésével.
4. Migrációkezelés: a repository nem tartalmaz teljes, hiteles történeti Supabase-migrációs láncot. A korábbi telepítő SQL-eket nem szabad visszamenőleg kitalált migrációkká alakítani. Új módosításokhoz előre haladó, időbélyegzett migrációfájlok szükségesek; a live schema és migration ledger staging-visszaállítási próba nélkül nem baselinizálható.
5. Rovatmodularizáció: a provider-orchestrator és AI gateway elkülönült, de a rovatfeldolgozók teljes szétválasztása még nem történt meg. Ez külön, fokozatos viselkedésmegőrző refaktor; a mostani javítás nem állíthatja késznek.
6. Hozzáférési modell: a frontend kézi indítási/rovat-helyreállítási hozzáférése a jelenlegi formában marad; további hitelesítési réteg bevezetése nem része a jóváhagyott javításnak.

### 14.3 Élesítési korlát – történeti auditkör

A fenti korlát a korábbi audit- és javítási PR scope-jára vonatkozott: production DB migration továbbra sem történt, és a jelenlegi javítás sem módosít éles táblát, RLS-policyt vagy RPC-t. A 2026-12-08-i külön jóváhagyás alapján azonban a PR #56 merge után három, a repositoryban deklarált Edge Function forrását külön deployoltuk; ezért a történeti korlátozás nem értelmezhető úgy, hogy ezek ma is csak lokális források lennének.

### 14.4 PR #55/#56 utáni igazolt állapot

**Történeti megjegyzés:** az alábbi bekezdések a 2026-12-08-i állapotot rögzítik. A 2026-12-09-i PR #72 ezt követően a WatchDogot kizárólag 06:05-ös schedule eseményre állította át, eltávolította a 06:15-ös és workflow_run riportutat, és a napi e-mailt külön 06:00-s kapuhoz kötötte. A jelenlegi szabályokat a 7. és 15. fejezet tartalmazza; az alábbi régi időzítési leírás nem aktuális.

- A PR #55 merge utáni main commit: `33b433abc66b3503ea61f9e0d6ab92f1e04a276a`.
- A PR #56 merge utáni és a jelen audit alapjául szolgáló main commit: `e2c0fb4efd973114e52c5f8a1b3b312dd62a6853`.
- A PR #56 a manifest-snapshot alapú kiadásszámlálást, a kézi publikációs Edge Functionök repo-forrását és konfigurációját, valamint a részletes AI-hívás telemetriát és rovatregressziókat tartalmazza.
- Külön jóváhagyás után élesített Edge Functionök: `manual-edition-dispatch` v4 ACTIVE; `manual-section-recovery` v4 ACTIVE; `manual-partial-publish` v3 ACTIVE.
- A production DB-n nem futott migration. A három Edge Function státusza és verziója a Supabase Functions listájából igazolt; a HTTP runtime smoke végrehajtása nem igazolt.
- A WatchDog schedule két DST-kompatibilis cronpárt használ (04:05/04:15 és 05:05/05:15 UTC); a timezone gate naponta a budapesti 06:05 és 06:15 helyi egyeztetést engedi át. A `workflow_run` befejezési esemény külön azonnali riportot indít. A két útvonal közös, tartós GitHub Actions artifact-nyugtával és sorosított concurrency csoporttal deduplikál.
- A WatchDog riport minden nap szükséges, sikeres kiadás esetén is. A kiadás e-mailjének sikeressége nem helyettesíti a WatchDog-jelentést.
- Az AGORA hírenként pontosan egy ellenőrzött eredeti cikk-URL-t használ; a belső forrásrekord és a cikkben megjelenő egyetlen hivatkozás ugyanarra a kiadóra és URL-re mutat.

A PR #57 és a ráépülő PR #58 a WatchDog-javítás mellett tévesen visszahozta az AGORA korábban felülírt kétforrásos követelményét. Ez dokumentációs és kódregresszió volt, nem új termékdöntés. A helyreállító PR #59 `ef089a105bb35295c118ca9c5df477384e724e26` commitként merge-ölve lett; minden AGORA-kapu, exportmetaadat, rangsorolási szabály, befagyasztott hírek kezelése és teszt visszaállt a hírenként pontosan egy ellenőrzött forrás + ugyanennek az egy hivatkozásnak a publikálása szerződésre. A PR #59 merge utáni külön AGORA-workflow egy régi M5/M6 tesztfixture-ben elavult forrásválasztási elvárást talált; a PR #60 `c72884cb39c1475726d9b7d70181f7f2786c7287` commitként a fixture-t az egyforrásos szabályhoz igazította. A PR #60 utáni mainen a dedikált AGORA RSS/pipeline tesztworkflow és a teljes Reliability Regression Tests is sikeres. A WatchDog PR #57-ben bevezetett változtatásai változatlanul megmaradtak. A PR #59/#60 nem módosított production adatbázist vagy Edge Functiont; a korábban külön jóváhagyott három Edge Function deployment változatlanul ACTIVE.


## 15. 2026-12-09-i teljes végponttól végpontig tartó audit

**Audit alap:** main 9af4f22a1b2e77ffdf6c655faa26ab27aefaee08; Supabase production projekt kfihibtnjymrfskygrcy (Synapse, ACTIVE_HEALTHY, eu-west-1); időzóna Europe/Budapest. Az audit read-only adatbázis-lekérdezéseket használt. A PR #72, #73, #74 és #75 mainre került. A PR #72/#73 a publikációs és kézbesítési útvonalat, a PR #74 a dokumentumhierarchiát, a PR #75 a WatchDog diagnosztikát és a valós napi cron parserét rendezte.

### 15.1 Napi manifest – elvárás és éles bizonyíték

| Követelmény | Elvárt működés | Audit eredménye | Javítás / következő lépés |
|---|---|---|---|
| Napi elemszám | 17 tartalmi elem | A jelenlegi edition_schedule.py 17-et ad; a 16 logikai rovatból 14 aktív. | PASS; a 17/16/14 invariáns tesztelve. |
| AGORA | 2 tartalmi blokk, 1 logikai rovat | A kód és a publikáló külön kezeli az AGORA-t; a régi éles snapshot eltérő szerkezetet használt. | PASS a jelenlegi kódban; történeti kiadásokat nem írunk át. |
| Research Frontier | 3 cikk naponta | A jelenlegi gépi manifest 3-at ír elő. | PASS a jelenlegi manifestben. |
| Páros/páratlan rotáció | Páros: The Thinker + Unsolved; páratlan: Fundamentals + Battlefield | A dátumtesztek és a 2026-12-09-i manifest odd ága ezt adja. | PASS. |
| Háromnapos rotáció | Kapitány a hídon → Napi szörnyvadászat → Team UP | A 2026-12-09-től induló tesztelt sorozat ezt a sorrendet adja; Team UP első napja 2026-12-11. | PASS. |
| Dátumhoz kötött alrotációk | World Explorer, Language of the Day, Closing determinisztikus | A kód dátumból választ, újrafuttatáskor azonos eredménnyel. | PASS; rotációs regressziós tesztek. |

**Történeti éles eltérés – 2026-12-09:** a Supabase-ban tárolt kiadás published, publication_mode=partial, planned_item_count=19 állapotú volt, published_at=2026-12-09 06:52:12 UTC (07:52 Budapest). 16 rekord volt elmentve és mind a 16 completed; a korábbi manifest 19-et várt. A pillanatkép 6 Research Frontier sort és két külön AGORA-pozíciót írt elő; az éles tételek között az AGORA két blokkja és a CISA Daily Challenge hiányzott. A régi e-mailküldő naplója ennek ellenére azt írta, hogy mindkét AGORA-rovat benne volt; a naplóüzenet feltétel nélkül állította ezt. A PR #73 a tartalmi diagnosztikát a tényleges editor_note értékekből számolja. Ez 3 hiányzó tartalmi pozíció, de 2 hiányzó logikai rovat (AGORA és CISA). Ez a PR #72 előtti, régi 19-es snapshot bizonyítéka, nem a mostani 17 elemű szerződés. A történeti kiadást változatlanul kell hagyni.

### 15.2 Napi futás és publikációs útvonal

| Követelmény | Implementáció / bizonyíték | Audit státusz | Javítás |
|---|---|---|---|
| Sikeres rovatok megőrzése | edition_stage_checkpoint.py, archívum-visszaállítás, edition_builder.py; a napi workflow csak hiányzó/pending/failed elemeket folytat. | Kódszinten és regressziós tesztekkel igazolt. | Első PR #72 utáni teljes ütemezett futás még szükséges. |
| Két teljes szerkesztői kör | edition_processor.py és közös severity-policy; HIGH/CRITICAL blokkol, NON/MINOR/MID elfogadott. | Regressziós tesztekkel igazolt; éles naplóban rovatonkénti körszámot kell ellenőrizni. | A WatchDog-jelentésben minden rovat első/második körét külön ellenőrizni. |
| Publikációs küszöb | publish_edition.py manifest alapján számolja a hiányzó logikai rovatokat; 0–3 engedett, 4+ blokkol. | PASS tesztekkel. | Nincs termékszabály-módosítás. |
| Supabase-visszaellenőrzés | A publisher csak online published visszaolvasás után jelez publikációs sikert. | Kódszinten és regressziós teszttel igazolt. | Az első új éles kiadásnál ellenőrizni a státuszt és a hiányzó rovatokat. |
| Archívum | Draft archívum visszaállítható, de nem tekinthető publikált kiadásnak; a régi draft nem blokkolhat újrapróbálkozást. | Javítva PR #72-ben, tesztelve. | Nincs további kódmódosítás; éles restore napló ellenőrzése szükséges. |
| E-mail | Csak 06:00 schedule kapun és igazolt publikáció után küldhető; kézi recovery nem kerülheti meg. | A PR #72 kimeneti escape-hibája mellett a kézi recovery workflow teljes napi e-mailt is küldött 07:52-kor. | PR #73 javítja a kimeneti sorokat, eltávolítja a kézi full-edition email lépést, megtartja az egy rovatra szóló kézi e-mailt, és pontosítja az AGORA e-maildiagnosztikát. |

**Korai e-mail-kapu hiba részlete:** a publication_timing.py korábban szó szerinti \n karaktereket írt a GITHUB_OUTPUT fájlba a valódi sorvége helyett. Emiatt a release és run outputok nem feltétlenül voltak külön GitHub Actions outputváltozók. A PR #73 ezt külön helperrel és téli/nyári publikációs, WatchDog-kimeneti teszttel javítja. A javítás merge-je előtt ne tekintsük az új 06:00/06:05 kaput működő éles szolgáltatásnak.

### 15.3 AI-provider és tokenaudit – 2026-12-09

A shard_ai_usage_events táblában a 2026-12-09-i kiadáshoz 54 provider-esemény szerepelt:

| Provider | API-próbálkozás | Rögzített token |
|---|---:|---:|
| Cloudflare Workers AI | 34 | 73 120 |
| Gemini | 8 | 11 975 |
| Groq | 12 | 16 635 |
| **Összesen** | **54** | **101 730** |

- A Gemini 8 naplózott hívásából 5 sikeres választ és 3 provider-hibát rögzített a telemetria. A napi kvótajelző a Gemini 20-as free-tier napi request limitjének kimerülését tartalmazta.
- A World Shards által naplózott 8 Gemini-hívás önmagában nem magyarázza meg a 20-as napi limit elérését. Más, ugyanazt a Gemini API-kulcsot használó workflow vagy nem naplózott közvetlen hívás is fogyaszthatta a keretet; ezt még vissza kell vezetni.
- 7 Groq-hívás unclassified rovatkóddal került be, összesen 8 880 tokennel. Ezek a 48244207371 napi futás és a 48248117181 kézi helyreállítás eseményei voltak; mindkettő az ac2cebb régi main commiton futott. Az érintett WHAT IF, VS, Monster Hunt és CISA collectorok jelenlegi main verziója már set_usage_context hívást tartalmaz. Ezért a régi telemetria történeti hibabizonyíték, nem bizonyított jelenlegi kódhiba; a következő éles futásnak kell igazolnia, hogy megszűnt.
- A lekérdezésben a tokenértékek nem voltak becsültként jelölve; a sikertelen provider-hívások tényleges tokenfogyasztása ismeretlen maradhat. Az ismeretlen érték nem nulla fogyasztás.
- A provider-sorrend a közös orchestratorban Gemini primary → Gemini secondary → Cloudflare → Groq; Gemini HTTP 429 után mindkét Gemini-modell letiltódik az adott Budapest-napra. Az AGORA külön motorja ugyanezt a 429 circuit breakert és Cloudflare/Groq sorrendet alkalmazza.
- A Cloudflare 4006 / success=false napi kvótajelzés felismerése jelen van a közös gatewayben és az AGORA külön motorjában.

**Javítás:** a rovatkontextus jelenlegi kódbeli beállítása megvan; a következő éles telemetriafutásban nulla unclassified esemény az elfogadási feltétel. A Gemini 20 request limit teljes felhasználását a teljes azonos kulcsot használó workflow-kra kell kiterjesztve auditálni. A szolgáltatói kvóta fennmaradó értékét nem szabad becsülni, ha nincs lekérdezhető API.

**A régi futás rovat-szintű hibái:**
- A 48244207371 napi futásban a CISA kérdésgenerálás több próbálkozás után is elbukott a régi szigorúbb szöveghossz-korlátokon; ezért nem került CISA rekord a 19-es kiadásba. A jelenlegi main már 60–120 szavas scenario, 80–140 szavas rationale és 7–50 szavas kérdés tartományt használ, és külön CISA-regressziós tesztekkel rendelkezik. A következő éles kiadásnak kell bizonyítania, hogy a rovat valóban elkészül.
- A 48246561035 kézi AGORA-helyreállítás a Gemini napi kvótájának kimerülése után Cloudflare/Groq failoverrel próbálkozott, de a nemzetközi hír teljes magyar fordítása nem volt elérhető, ezért az AGORA szerkezeti kapuja helyesen blokkolta a mentést. A régi ac2cebb kód még nem próbált Groq szemantikai fordítási tartalékot hiányos Cloudflare-válasz esetén. A jelenlegi main már ellenőrzi a hiányos fordítást, Groq-fallbacket próbál, majd független nyelvi/tényhűségi QA-t futtat. Ezt a javítást éles AGORA-futással még igazolni kell.
- A 48246635373 és 48249075801 kézi helyreállítások a Fundamentals és Battlefield rovatot sikeresen újragenerálták. A 48248117181 CISA-helyreállítás újra elbukott; nem talált újra felhasználható jelöltet.
- A régi futásban a WHAT IF, Monster Hunt és VS Groq fallbackje működött, de a telemetria a fenti régi kód miatt unclassified értéket rögzített.

### 15.4 Minőségkapuk és modulhatárok

- A rovatokhoz külön validációs szerződés és regressziós tesztek léteznek; az AGORA külön determinisztikus, szemantikai és offline export kaput használ.
- A rovat-specifikus ellenőrzések tényleges implementációja többek között world_shards/editorial_quality.py, world_shards/section_handlers/, a rovatgyűjtők és a hozzájuk tartozó tesztek között oszlik meg.
- **Fontos architekturális korlát:** a world_shards/section_processors.py jelenlegi process_section() függvénye minden regisztrált rovatnál a befecskendezett legacy feldolgozót hívja. A handler-modulok nem jelentik azt, hogy minden rovat már önálló workerre állt át. A teljes moduláris feldolgozás még nincs kész; ezt a dokumentáció nem állíthatja befejezettnek.
- A jelenlegi tesztfuttatás a 57 lépéses Reliability Regression Tests workflowban sikeres volt, de az éles tartalom minőségét továbbra is a rovatonkénti quality-gate események és a tényleges kiadási tételek alapján kell értékelni.

### 15.5 Frontend, Edge Function és Supabase production

**Frontend helyreállítási útvonal:**
- A frontend/app.js lekéri a mai draft/published kiadás helyreállítási állapotát.
- A hiányzó logikai rovatokhoz külön gombot jelenít meg; az AGORA egyetlen gomb, amely a Magyar és World blokkot együtt kezeli.
- A kiválasztott rovatot a manual-section-recovery Edge Function a world-shards-manual-section-recovery.yml workflow-ba küldi. A többi elfogadott rovatot nem indítja újra.
- A külön rovat-helyreállítás siker után csak az érintett rovat e-mailjét küldheti. A kézi recovery workflow nem küldhet teljes napi kiadás e-mailt; azt kizárólag a 06:00-s napi workflow végezheti. A send-edition-email és world-shards-email-resend külön, kifejezetten elindított adminisztratív újraküldési útvonal; a world-shards-manual-partial-publish pedig külön, a három provider kvótakimerülése után használható vészútvonal.

**Éles Edge Function ellenőrzés:**

| Edge Function | Production verzió | Állapot | Repo-forrás egyezik |
|---|---:|---|---|
| manual-section-recovery | 5 | ACTIVE | Igen |
| manual-edition-dispatch | 5 | ACTIVE | Igen |
| manual-partial-publish | 4 | ACTIVE | Igen |
| email-rating | 5 | ACTIVE | Igen |

Mind a négy Edge Function verify_jwt=false beállítással fut. A manuális recovery endpoint csak a mai budapesti dátum hiányzó rovatát fogadja el; a kézi napi indítás napi egy kérésre korlátozott; a kézi részleges publikálás mindhárom AI-provider igazolt napi kvótakimerülését követeli meg. A publikus endpointok és a service-role működés kockázatát a hozzáférési szerződés részeként dokumentálni kell. Az Edge Function kódok repository-forrással egyeznek, de HTTP runtime smoke teszt ebben az auditban nem futott.

**Supabase production:**
- Projektállapot: ACTIVE_HEALTHY; PostgreSQL 17.
- A public sémában 19 tábla található; mind a 19 táblán RLS engedélyezett. Ez nem bizonyítja önmagában, hogy minden policy üzleti szempontból helyes.
- A migration ledger 7 bejegyzést tartalmaz; a repository supabase/migrations/ mappájában 2 migrációs fájl található. A kettő közötti eltérést rendezni kell, mielőtt új schema migration vagy reprodukálható környezetépítés készül.
- Supabase Advisor figyelmeztetések: 3 publikus SECURITY DEFINER RPC anon EXECUTE jogosultsággal (get_agora_vote_summaries, get_article_rating_summaries, submit_agora_vote); 1 mutable search_path figyelmeztetés a set_updated_at függvényen; 9 RLS initplan teljesítményfigyelmeztetés.
- Ezeket nem módosítottuk. A publikus vote/rating API-k hozzáférési szerződését és a függvények tényleges jogosultságát célzottan kell felülvizsgálni; a figyelmeztetés önmagában nem bizonyít kihasználható sérülékenységet.
- A PR #72 és a jelen audit nem módosított production adatbázist, migrációt vagy Edge Functiont.

### 15.6 WatchDog diagnosztikai audit

A PR #72 utáni WatchDog riport már tartalmazta a provider összesített tokenfogyasztását, a rovatonkénti összesített tokenmennyiséget, a strukturált quality-gate eseményeket és néhány másodlagos generálási naplójelet. A teljes követelményhez azonban három hiány maradt:
- A rovatonkénti tokenösszeg nem volt Gemini / Cloudflare / Groq providerre bontva.
- A quality-gate riport csak a ténylegesen naplózott eseményeket mutatta; az aktív manifest azon rovatainál, ahol a kapu el sem indult, nem volt explicit „NEM FUTOTT” sor.
- Ha még nem létezett shard_editions sor, a section_health nem adott vissza hiányzó rovatokat. A második kör és a provider-failover naplószintű összefoglalása sem volt teljes.

A PR #75 ezeket javította, és mainre került:
- A 06:00 publikációs kapu a napi workflow tényleges 0 22-23,0-5 * * * cron óratartományát és a nyári/téli UTC-eltolást is helyesen feldolgozza; külön regressziós teszt ellenőrzi a pontos production cron kifejezést.
- Rovat × provider token/hívás mátrix Gemini, Cloudflare és Groq oszlopokkal; ismeretlen token külön jelölve.
- Minden aktív manifest-rovat explicit quality státusza: ÁTMENETT / ELBUKOTT / NEM MÉRHETŐ / NEM FUTOTT.
- A ROVAT-SZINTŰ GENERÁLÁSI PRÓBÁLKOZÁS naplók feldolgozása: első/második szerkesztői kör és tényleges provider-tartalék útvonal.
- Fallback/failover/degraded jelölések bekerülnek a másodlagos műveletek összesítésébe.
- Ha az adott naphoz még nincs edition rekord, a WatchDog a dátumspecifikus manifest összes aktív logikai rovatát nem igazolt/hiányzó állapotként sorolja fel.

A hátralévő tokenkeret továbbra is „nem lekérdezhető”, ha a provider API nem ad hiteles maradékértéket; a WatchDog nem becsül kvótát.

### 15.7 Javítási sorrend és elfogadási bizonyíték

1. **P0 – 06:00/06:05 kimeneti, cron- és kézbesítési útvonal:** PR #73 és PR #75 mainre került, CI sikeres; egy valós ütemezett 06:00-s napi futás és 06:05-ös WatchDog-futás még szükséges. Elvárt bizonyíték: külön release=true / run=true output, a teljes napi e-mail kizárólag a napi workflowból megy ki, a kézi recovery csak egy rovat e-mailjét küldheti, és egyetlen WatchDog-nyugta készül.
2. **P1 – AI telemetria-hozzárendelés:** a régi 7 unclassified Groq-hívás forrása azonosítva: az ac2cebb commiton futó WHAT IF, VS, Monster Hunt és CISA gyűjtők. A jelenlegi mainben a kontextusbeállítás már szerepel; elfogadás: a következő éles futásban nulla unclassified esemény.
3. **P1 – Gemini kvóta okának feltárása:** az összes azonos API-kulcsot használó workflow és minden közvetlen Gemini-hívás leltára; a 20-as limitből felhasznált hívások és a World Shards 8 naplózott hívásának összevetése.
4. **Lezárva – Manifest-számlálás egységesítése:** az edition_builder.validate_edition_selection() külön Research Frontier és AGORA logikai rovatként számol; a PR #73 4 hibás rovatot elfedő regressziós esete is sikeres CI-t kapott.
5. **P2 – Migrációs forrásigazság:** a 7 production ledger-bejegyzés és a 2 repository migrációs fájl eltérésének dokumentált egyeztetése; staging-visszaállítási próba nélkül nincs baselining.
6. **P2 – Supabase hozzáférési audit:** a három publikus SECURITY DEFINER RPC és a trigger search_path célzott felülvizsgálata. Módosítás csak külön, konkrét hozzáférési és visszaállítási tervvel.
7. **P2 – Edge Function runtime smoke:** GET státuszlekérdezés, hibás dátum, hiányzó rovat, nem aktív rovat és sikeres GitHub dispatch ellenőrzése tesztkiadáson; valós rovat-helyreállítás csak jóváhagyott éles helyzetben.
9. **P1 – WatchDog diagnosztika:** a PR #75 per-rovat provider-mátrixa, minden aktív rovat quality státusza, round 1/2 és fallback összesítése, valamint a no-edition missing lista mainre került és CI-ben sikeres; az első 06:05-ös éles riport után zárható le.
8. **P3 – Rovatmodularizáció:** a legacy processorból a handler-regiszterbe történő átállás rovatonként, viselkedésmegőrző tesztekkel; nem része a 06:00/06:05 sürgős javításnak.

### 15.8 AGORA – 2026-12-09-i éles helyreállítási futás és minőségkapu-javítás

**Vizsgált futás:** GitHub Actions run 48336470004, kézi, kizárólag AGORA-rovat helyreállítás; a futás a 5b5a994 commiton indult. A helyreállítás sikertelen volt, és az AGORA új rekordjai nem kerültek mentésre.

**Megfigyelt hibatípusok:**
- Gemini elsődleges hívások többször 90 másodperces timeouttal vagy HTTP 503-mal tértek vissza.
- A Cloudflare és a Groq több véleménygenerálási kérésnél érvényes JSON-t, de üres vagy hiányzó position mezőt adott.
- A generátor ezután helyi determinisztikus vélemény- és VITA-pótlást készített. Ezek formailag részben megfelelőnek látszhattak, de nem bizonyították a történelmi személy saját, a konkrét hírre alkalmazott érvelését.
- A VITA helyi pótlása nem minden esetben ütköztette ténylegesen a két érvet.
- A nemzetközi fordítás Cloudflare/Groq után is hiányos maradt; a forrásszöveget megőrző helyettesítő nem teljes magyar fordítás, ezért a szerkezeti kapu helyesen blokkolta.
- A hibás Cloudflare/Groq véleményválasz után a rendszer ugyanarra a Groq szolgáltatóra egy fölösleges második kérést is indíthatott.

**Gyökérok:** a korábbi determinisztikus QA főként mondat-/szószámot, mezőket és laza lexikai kapcsolatot vizsgált; nem tiltotta egyértelműen a helyi sablonpótlás publikálását, és nem követelte meg a négy kérdés egyediségét, a vélemények személy-/eseményazonosságát, illetve a VITA mindkét állásponthoz való érdemi kapcsolódását.

**Javítási szerződés:**
- Helyi determinisztikus vélemény-, kérdés- vagy VITA-pótlás nem publikálható. Ez nem tiltja a Gemini → Cloudflare → Groq szolgáltatói láncban ténylegesen előállított, teljes tartalom használatát.
- A vélemény személyazonosítója és eseményazonosítója egyezzen a kiválasztott személlyel és a saját hírrel.
- A két vélemény legyen tartalmilag különböző; a négy kérdés legyen egyedi és a saját véleményhez kötött.
- A VITA legalább két érdemi tartalmi elemmel kapcsolódjon mindkét állásponthoz.
- A source_preserving_fallback nem fordítás, nem fogadható el magyar szövegként.
- Ha a provider lánc után csak helyi sablonpótlás marad, az AGORA blokkoljon, és a következő szerkesztői kör kizárólag az AGORA hiányzó/hibás tartalmát próbálja újragenerálni.
- Ha a provider lánc már Groq-választ adott, ugyanarra a hibás válaszra ne induljon automatikus második Groq-kérés.

**Kódállapot:** a fenti javítások a PR #77 ágban készültek el; a merge elfogadási feltétele a teljes AGORA tesztcsomag, a teljes Reliability Regression Tests és a WatchDog ellenőrzés sikeres futása. Production adatbázis, Edge Function és élő tartalom nem módosulhat a PR merge következtében.
 
**Audit-összegzés:** a jelenlegi termékmanifest 17 tartalmi elemre és 16 logikai rovatra egyértelmű. A kiadási, rovat-helyreállítási, provider-failover és frontend kód jelentős része tesztelt; a timing output- és cron-parser javítások mainre kerültek és CI-ben sikeresek. A tényleges éles 06:00/06:05 kézbesítés az első ütemezett reggeli futásig nem igazolt. A legfontosabb további minőségi/üzemeltetési hiány a 7 unclassified Groq-esemény és a Gemini 20-as kvótájának nem teljesen megmagyarázott fogyása. A production DB biztonsági figyelmeztetések nem kerültek automatikusan módosításra.


## 15.9 2026-12-10-i tesztkiadás – rovatstabilitási hibák és tartós javítási szerződés

**Vizsgált futás:** GitHub Actions run 48502897891, push-triggerelt tesztkiadás, 2026-12-10 dátummal. A kiadás e-mailes publikációja a push esemény miatt tiltva volt. A tartalomállapot a tesztengedély alapján a production Supabase adatbázisba kerülhetett. A futás a kiadvány-összeállításnál leállt; nem történt publikáció.

**Bizonyított blokkoló rovatok:** AGORA, CISA Daily Challenge, Language of the Day és Unsolved. A négy hiányzó rovat meghaladta a legfeljebb három hibás/hiányzó rovatra vonatkozó publikációs küszöböt. A küszöb változatlanul érvényes; a minőségkapuk gyengítése nem elfogadható megoldás.

**Rovatonkénti gyökérok és tartós javítási szerződés:**

1. **AGORA – fordítási szemantikai javítás**
   - A Gemini átmeneti HTTP 503 hibái után a Cloudflare/Groq lánc működésbe lépett, de a magyar fordításban a „strapless” jelentése „pántos” lett „pánt nélküli” helyett. A független tényhűségi kapu helyesen blokkolta a hibás fordítást.
   - Elvárás: a fordítási QA konkrét, javítható tényhibát nevezzen meg. Elutasítás után célzott javítás indulhat másik szolgáltatóval, amely megkapja az eredeti szöveget, a hibás fordítást és az ellenőrzés indokát. A javító nem hitelesítheti saját munkáját; a javított szöveget másik elérhető szolgáltató ellenőrzi újra.
   - A tényhűségi kapu nem lazítható. Ha nincs független ellenőrző vagy a javítás továbbra is hibás, az AGORA blokkol. A forrásszöveg egyszerű visszahelyettesítése nem magyar fordítás, nem publikálható.

2. **CISA Daily Challenge – az auditor függetlenségének pontos értelmezése**
   - A generálás Gemini-hibák után Cloudflare/Groq szolgáltatókat használt, de a független ellenőrző az auditor bizonyítékkérését és kontrollvizsgálatát tévesen vezetői döntéshozatalnak minősítette.
   - Elvárás: a QA különböztesse meg az auditor jogos tevékenységeit (kontrollteszt, bizonyítékkérés és -értékelés, megállapítás dokumentálása, kockázatjelentés, ajánlás) a tiltott operatív szerepektől (kontroll végrehajtása, vezetői jóváhagyás, munkatársak utasítása, megoldás implementálása).
   - A szakmai egyediség és az egyetlen legjobb válasz ellenőrzése változatlanul kötelező. Az auditorfüggetlenségi szabály nem használható általános, téves elutasítási indokként.

3. **Language of the Day – ismétlődő, előre szerkesztett tartalom deduplikációja**
   - A rovat dátumhoz kötött, előre szerkesztett nyelvi leckéket használ. A source_url ugyanarra a Wikimedia Commons illusztráció-/licencoldalra mutathat több különböző szócikknél is; ez nem egyedi cikkazonosító.
   - Elvárás: a preedited_record=true, language_of_day és language_variant_index mezőkkel azonosított Language of the Day rekordok nem eshetnek ki a 365 napos globális URL-/címduplikáció miatt. A dátumszűrés és a napi idempotens mentés továbbra is biztosítja, hogy ugyanazon kiadási dátumhoz ne kerüljön több lecke.
   - A globális duplikációszűrés a hírek, tanulmányok és más egyedi forrású tartalmak esetében változatlanul működik.

4. **Unsolved – bizonyítékalapú, diagnosztizálható jelöltkezelés**
   - A gyűjtő 572 kihagyást és 0 mentett jelöltet jelentett, de a korábbi napló nem bontotta le, hogy a jelöltek a tartalmi minőségi szűrőn, az URL-duplikáción vagy a már meglévő adatbázisrekordon estek-e ki.
   - Elvárás: a jelölt egy konkrétan azonosítható eset legyen, és a forrásszöveg tartalmazzon explicit, megoldatlan kérdésre utaló bizonyítékot. Nem követelhető meg két egymást átfedő, szó szerinti mintakifejezés egyidejű előfordulása, ha a névvel azonosított eset és az explicit bizonyíték már alátámasztja a rovat relevanciáját.
   - A gyűjtő és az összeállító ugyanazt a tartalmi elvet alkalmazza. A kizárásokat külön okkódokkal kell naplózni (pl. rövid kivonat, általános cím, hiányzó megoldatlansági bizonyíték, adatbázisban már létező URL, futáson belüli URL-duplikáció). A gyűjtő nem jelenthet pusztán egy összesített „skipped” számot.
   - Az AI-szerkesztő továbbra is ellenőrzi, hogy a konkrét eset valóban nyitott kérdés-e; a gyűjtő szűrőjének lazítása nem engedélyezi a publikálást önmagában.

**Kötelező regressziós tesztek:**
- A Language of the Day eltérő napi változatai azonos Wikimedia licenc-/illusztrációs URL mellett sem számítanak globális duplikátumnak.
- A CISA független ellenőrzője nem minősíti vezetői döntésnek a bizonyítékkérést és a kontrollvizsgálatot.
- Az Unsolved elfogadja a névvel azonosított esetet explicit, de második mintakifejezést nem tartalmazó bizonyíték mellett; az általános történelmi áttekintéseket továbbra is elutasítja.
- A kiadványépítő Unsolved-kapuja ugyanazokat az explicit bizonyítékokat fogadja el, mint a gyűjtő.
- Az AGORA hibás fordítás után célzott javítást és a javítótól független újraellenőrzést végez; hibás fordítást nem enged át.

**Publikációs szabály:** a legfeljebb három hiányzó rovatra vonatkozó küszöb, a szigorú AGORA tényhűségi kapu és a kézi/automatikus rovat-helyreállítás különválasztása változatlan. A javítások nem írhatják felül a manifest rovat- és elemszámát.


## 15.10 2026-12-10 – közös AI-bírálati, mentési és AGORA-fordítási helyreállítás

**Állapot:** fejlesztési ág; merge és éles telepítés előtt teljes CI/regressziós ellenőrzés szükséges.

### Közös AI-bírálati protokoll – What If, VS, Napi szörnyvadászat

- A tartalomgenerálás, a determinisztikus ellenőrzés és az AI-szerkesztői bírálat külön művelet.
- Ha az AI-bírálat JSON-ja hibás, csonkolt vagy kötelező mezőt hagy ki, az technikai bírálati hiba, nem bizonyított tartalmi hiba.
- Ilyenkor kizárólag a bírálat ismétlődik meg a Groq strukturált JSON-válaszával; a már elkészült tartalom nem generálódik újra.
- A bírálat minden rovatnál köteles kitölteni az összes rovat-specifikus logikai feltételt, a severity értéket és a konkrét indoklást.
- Ha a második bírálat is hiányos vagy nem értékelhető, a minőségi kapu zárva marad. Hiányzó mező nem pótolható automatikus true értékkel.
- Érvényes HIGH/CRITICAL bírálat továbbra is célzott tartalmi javítást indít; a MINOR/MID eredmény elfogadási szabálya változatlan.

### Elfogadott tartalom adatbázis-mentése

- A már elfogadott tartalom mentése és readback ellenőrzése legfeljebb három alkalommal ismételhető.
- Az ismétlés kizárólag az adatbázis-mentést és a mentett sor ellenőrzését végzi; nem indíthat új generálást vagy új minőségi bírálatot.
- A mentés csak akkor sikeres, ha a visszaolvasott rekord státusza completed, és a cím, összefoglaló, valamint törzsszöveg nem üres.
- A napló rögzíti a próbálkozás sorszámát, a visszaolvasott státuszt és az üres mezőket. Három sikertelen próbálkozás után a rovat hibás marad, de az elfogadott generált tartalom a helyreállítási folyamatban megőrzendő.

### AGORA – mezőszintű fordítási helyreállítás

- A nemzetközi AGORA magyar címe és magyar összefoglalója külön minőségi mező.
- A független fordításellenőrző külön értékeli a címet és az összefoglalót (title_approved, summary_approved), a tényhűséget, a természetes magyar nyelvet és a teljességet.
- Ha csak az egyik mező hibás vagy hiányzik, kizárólag azt a mezőt szabad javítani; az elfogadott másik mezőt változatlanul kell megőrizni.
- A javítás megkapja az eredeti forrásszöveget, a jelenlegi fordítást, a javítandó mező nevét és a konkrét QA-indokot.
- A javító szolgáltató nem hitelesítheti saját munkáját. A javított mezőt másik elérhető szolgáltató ellenőrzi újra.
- A hiányos, lefordítatlan vagy tényhibás mező nem publikálható. Ha nincs független ellenőrző vagy a javítás nem megfelelő, az AGORA blokkol.

**Bizonyító tesztkövetelmények:** hiányos bírálat után csak a bírálat ismétlődjön; a hiányos Groq-bírálat se nyissa ki a kaput; a már elfogadott tartalom mentési hibája ne indítson új generálást; AGORA esetén az egyik hibás mező javítása ne írja át az elfogadott másik mezőt; azonos szolgáltató nem végezheti a javítást és annak független hitelesítését.

**Korlát:** ez a fejlesztési ág nem hajt végre production adatbázis-módosítást, Edge Function telepítést, kiadvány-publikálást vagy e-mailküldést.

### 15.11 2026-12-11 – AGORA provider-séma helyreállítása

A véleménygenerálás fogyasztott mezője a `position`, ezért a régi `sections[].draft_text` sémát el kell távolítani. A Gemini, Cloudflare Workers AI és Groq ugyanazt a műveletspecifikus JSON-sémát kapja meg. Minden válasz kötelező mezőit és beágyazott JSON-típusait a feldolgozás előtt validálni kell. A hiányos, de szintaktikailag érvényes JSON nem elfogadható. A már Groq által megkísérelt műveletre nem indulhat újabb Groq-hívás. A javítás nem lazítja az AGORA tartalmi kapuit, és nem tesz publikálhatóvá helyi determinisztikus vélemény- vagy vita-pótlást.

### 15.12 2026-12-11 – Unsolved egységes bizonyítékalapú kapu

A gyűjtő, a kiadvány-összeállító és a szerkesztői minőségkapu ugyanazt a `unsolved_candidate_rejection_reason` szabályt használja. A konkrét eset azonosítása és az explicit, a forráskivonatban szereplő megoldatlansági bizonyíték kötelező; a generált szövegben szereplő kérdőjel önmagában nem elegendő. A kizárás okkódja naplózandó, hogy a jelölthiány megkülönböztethető legyen a hálózati hibától, az URL-duplikációtól és az adatbázisban már létező rekordtól. A tartalmi bizonyítékkapu nem lazítható.
