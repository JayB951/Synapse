# AGORA – megvalósítási specifikáció

Állapot: elfogadott alapelvek, megvalósítás alatt  
Projekt: WORLD SHARDS / SYNAPSE  
Prioritás: elsődleges fejlesztési cél

## 1. Cél

Az AGORA a WORLD SHARDS napi közéleti-történelmi rovata. Naponta két aktuális eseményt dolgoz fel:
- egy magyarországi / magyar vonatkozású hírt;
- egy nemzetközi hírt.

Mindkét hírhez két, az esemény szempontjából releváns történelmi személyiség kapcsolódik. Ez naponta összesen négy történelmi véleményt jelent.

## 2. Kötelező szerkesztési alapelv

A hírválasztást kizárólag az alábbi szakmai szempontok határozzák meg:
- az esemény jelentősége és közérdekűsége;
- hírérték;
- aktualitás;
- a tények ellenőrizhetősége;
- több, egymástól független forrásból történő megerősíthetőség.

NINCS:
- politikai kiegyensúlyozási kvóta;
- bal–jobb vagy kormány–ellenzék arány;
- szerkesztőségi irányultság szerinti súlyozás;
- kötelező politikai nézőpont-egyensúly.

A források sokfélesége kizárólag a tényellenőrzést és a torzítások felismerését szolgálja. Egy esemény jelentősége nem attól függ, hogy mely politikai szereplőnek kedvez vagy árt.

## 3. Napi tartalmi kimenet

Minden napi kiadásban:
- pontosan 1 magyar hír;
- pontosan 1 nemzetközi hír;
- hírenként 2 releváns történelmi személyiség;
- személyenként 1 konkrét, hírspecifikus vélemény és 1 visszakérdezés.

A személy ne általános világnézeti esszét vagy történelmi szerepjátékot írjon, hanem karakteres, konkrét véleményt mondjon a hírről. A vélemény térjen ki a döntésre, az érdekekre és a várható következményekre. Személyenként egy, a konkrét hírhez kötött provokatív visszakérdezés is szükséges.

## 4. Történelmi hitelesség

- A személyiségek kiválasztása az adott eseményhez való tényleges gondolati, szakmai vagy történelmi relevancián alapul.
- A kommentár dokumentált művekre, beszédekre, levelekre, döntésekre és hiteles történeti feldolgozásokra támaszkodjon.
- Nem tulajdonítható nekik kitalált, szó szerinti idézet.
- A mai eseményre adott gondolatkísérletet egyértelműen rekonstruált, hipotetikus értelmezésként kell jelölni.
- A történelmi személyiség nézeteit nem szabad leegyszerűsíteni vagy mai politikai kategóriákba kényszeríteni.
- A kommentár forrásai és az esemény tényszerű forrásai külön legyenek kezelve.

## 5. Javasolt technikai felépítés

Az AGORA külön modul legyen a meglévő SYNAPSE/WORLD SHARDS rendszerben; a jelenlegi gyűjtőket, publikációs folyamatot és napi kiadást nem írjuk át szükségtelenül.

Adatfolyam:
1. RSS-források lekérése.
2. Hírek egységesítése közös rekordformára.
3. Duplikátumok és ugyanazon eseményhez tartozó cikkek csoportosítása.
4. Frissesség, jelentőség, forrásmegerősítés és ellenőrizhetőség szerinti rangsorolás.
5. Magyar és nemzetközi jelöltlista kialakítása.
6. Naponta egy-egy hír kiválasztása.
7. Történelmi személyiségek kiválasztása és forrásprofilok hozzárendelése.
8. Hat kommentár előállítása és forrásellenőrzése.
9. AGORA tartalom átadása a meglévő kiadványépítőnek.

Az első verzió ingyenes forrásokra és a meglévő GitHub Actions + Supabase Free infrastruktúrára épüljön. Fizetős AI/API-szolgáltatás nem lehet kötelező függőség.

## 6. Hírgyűjtési és rangsorolási szabályok

- RSS legyen az elsődleges gyűjtési módszer, ahol megbízható feed áll rendelkezésre.
- A cikk eredeti forrásoldalára mutató URL-t kell tárolni; feed- vagy API-végpont nem helyettesítheti a cikk forráslinkjét.
- A hír megjelenési idejét és a gyűjtés idejét külön kell tárolni.
- Az azonos eseményről szóló cikkeket csoportosítani kell, nem külön hírekként kezelni.
- A forrásmegerősítésnél az egymástól független szerkesztőségeket kell számolni, nem a cikkek puszta darabszámát.
- A rangsorolás súlyai legyenek átláthatók és tesztelhetők.
- A politikai irányultság nem lehet rangsorolási mező vagy pontozási tényező.
- Bizonytalan, ellentmondásos vagy még fejlődő eseménynél a bizonytalanságot meg kell őrizni; nem szabad tényt állítani feltételezésből.
- A gyűjtő kezdetben csak jelölteket ment; nem küld ki automatikusan kiadást.

## 7. Mérföldkövek

### M0 – Alapelvek és specifikáció
- [x] Napi 2 hír: 1 magyar, 1 nemzetközi.
- [x] Hírenként 2 releváns történelmi személyiség.
- [x] Személyenként egy konkrét vélemény és egy hírspecifikus visszakérdezés.
- [x] Hírérték-alapú kiválasztás politikai kvóta nélkül.
- [x] Forrásalapú történelmi rekonstrukció, kitalált idézetek nélkül.

### M1 – Hírforrások és RSS-gyűjtő
- Ingyenes, stabil magyar és nemzetközi RSS-források kiválasztása.
- RSS parser és egységes belső adatmodell.
- Dátum-, URL-, cím- és forrásnormalizálás.
- Hibás feedek és duplikátumok kezelése.
- Tesztek hálózati hívás nélkül, mintafeedekkel.

### M2 – Eseménycsoportosítás és rangsorolás
- [ ] M2.1: determinisztikus, külső függőség nélküli első eseménycsoportosító (CI-ellenőrzés folyamatban).
- [x] Magyar és nemzetközi hírek külön csoportban maradnak.
- [x] Azonos URL több forrásból megőrzi a forrásonkénti rekordokat.
- [x] Fuzzy cím-egyezés csak azonos nyelven, 72 órás időablakban.
- [x] Hiányzó dátumnál csak azonos URL alapján történik csoportosítás.
- [ ] M2.2: éles jelöltlistán történő kézi minőségellenőrzés és küszöbhangolás.
- Ugyanazon esemény cikkeinek csoportosítása.
- Független források számítása.
- Frissesség, jelentőség, közérdekűség, ellenőrizhetőség pontozása.
- Külön magyar és nemzetközi shortlist.
- Napi 1+1 kiválasztás és naplózás.

#### M2.2–M2.4 – Feldolgozó pipeline (implementálva, kézi hangolás még hátravan)

- [x] RSS-gyűjtés és M2.1 eseménycsoportosítás összekötése.
- [x] Determinisztikus, 0–100 pontos bizonyíték/frissesség pontozás.
- [x] Külön magyar és nemzetközi shortlist.
- [x] Napi 1+1 szerkesztőségi javaslat, ha van megfelelő friss jelölt.
- [x] JSON-kimenet, forrás- és feldolgozási metaadatok.
- [x] Offline tesztek és GitHub Actions ellenőrzés.
- [x] Nincs automatikus publikálás, adatbázis-írás vagy fizetős API-függőség.

A pontozás összetevői: frissesség (40), független források (30), lefedettség/cikkszám (15), metaadat-teljesség (15). A pontszám nem állítja, hogy automatikusan megméri az esemény valódi közérdekű jelentőségét; ezt továbbra is szerkesztői döntésként kell értékelni. Politikai irányultság nem bemenet. Minden javaslat kötelező emberi szerkesztői ellenőrzést igényel.

Futtatás:
- Éles RSS-gyűjtéssel: `python agora_pipeline.py`
- Korábbi gyűjtés feldolgozása: `python agora_pipeline.py --input collector_output.json --output agora_candidates.json`

A kézi minőségellenőrzés, a pontozási küszöbök valós feedeken történő hangolása és a 14 napos próbaüzem továbbra is külön feladat.

### M3 – Történelmi személyiségek adatbázisa

Állapot: 111 fős, bővített gondolkodási profilokkal ellátott katalógus és kétlépcsős AI-relevanciakapus kiválasztás elkészült.

- [x] 111 történelmi személyiség strukturált profilja.
- [x] Korszak, szakterület, relevanciatémák, keresőkifejezések és dokumentált alapelvek.
- [x] Művek, archívumok és forráslinkek profilhoz kötése.
- [x] Történeti korlátok és anakronizmus-veszélyek rögzítése.
- [x] Cím + elérhető cikkösszefoglaló alapján magyarázható kulcsszavas illesztés.
- [x] Bővített, több területre kiterjedő személyiségprofilok.
- [x] 5–8 jelöltből kétlépcsős kiválasztás és egyenkénti relevanciakapuzás.
- [x] Pontosan két végső személy; gyenge vagy nem igazolható kapcsolódás esetén nincs kényszerített párosítás.
- [ ] Katalógus bővítése és forráslinkek egyenkénti szerkesztői ellenőrzése.
- [ ] Ismétlődés-rotáció tartós naplózása.

A kiválasztás témakapcsolatot jelez, nem politikai egyetértést vagy támogatást. A kulcsszavas pontszám előzetes relevanciajelzés, minden személyi hozzárendelés emberi ellenőrzést igényel.

### M4 – Kommentármotor

Állapot: két szereplős, hírspecifikus véleménygenerálás és külön relevanciavizsgálat bekötve.

- [x] Személyenként egy hírspecifikus vélemény és egy konkrét visszakérdezés.
- [x] Minden részhez kutatási kérdések és profilhoz kötött történelmi forráslinkek.
- [x] Dokumentált alapelvek és személyhez kötött történeti korlátok átadása.
- [x] Hipotetikus rekonstrukció kötelező jelölése.
- [x] Szó szerinti idézet csak pontos forrás és hely megadásával használható.
- [x] Mai tényállításokhoz aktuális hírforrás, történelmi állításokhoz történeti forrás szükséges.
- [x] Nincs kitalált idézet, automatikus publikálás vagy fizetős AI/API-függőség.
- [ ] Szerkesztői kutatás és a kommentárszövegek megírása/generálása.
- [ ] Történeti források és minden állítás tételes ellenőrzése.

Futtatás:
`python agora_pipeline.py --output agora_candidates.json`
`python agora_daily_editorial.py --input agora_candidates.json --output agora_editorial.json`

A két parancs a napi hírjavaslatokat, a személyi hozzárendeléseket és a kommentár-vázakat előkészíti. A kommentár-részek üres kutatási vázak, nem publikálható szövegek.


### Kézi, valós RSS-próba

A `.github/workflows/agora-daily-preview.yml` workflow kézzel indítható a GitHub Actions felületéről. Lekéri az aktuális RSS-jelölteket, elkészíti a rangsort, hozzárendeli a történelmi személyiségeket, majd 7 napig elérhető ZIP-artifactként elmenti az előnézeti JSON-fájlokat. Nem publikál és nem ír adatbázisba.

### M5 – Szerkesztési minőségbiztosítás

Állapot: determinisztikus QA-kapuk és relevanciakapus ellenőrzés elkészült.

- [x] Pontosan két külön esemény ellenőrzése: egy magyar és egy nemzetközi.
- [x] 72 órás frissességi kapu.
- [x] Legalább két független kiadó és két eredeti cikk-URL megkövetelése.
- [x] Publikálási dátumok és kivonatok ellenőrzése.
- [x] Pontosan két külön történelmi személyiség megkövetelése hírenként.
- [x] Mindkét vélemény, relevanciakapcsolat, visszakérdezés és történeti forrás ellenőrzése.
- [x] Emberi tényellenőrzés, történeti forrásellenőrzés, anakronizmus- és idézetellenőrzés.
- [x] Szerkesztő, ellenőrzési időpont és jóváhagyás rögzítése.
- [x] Jóváhagyás nélkül az M6 export blokkolása.
- [ ] Valós hírek és kommentárok szerkesztői ellenőrzése, a sablon kitöltése.

A legalább két független kiadó kemény jóváhagyási feltétel. Egyforrásos esemény a jelöltlistában továbbra is látható lehet, de nem kerülhet jóváhagyott AGORA-kiadásba.

Futtatás:
`python agora_editorial_qa.py --input agora_candidates.json --editorial agora_editorial.json --review-template agora_review_template.json --output agora_qa_report.json --allow-pending`

A létrejövő `agora_review_template.json` kitöltése után a QA újrafuttatható `--review agora_review_template.json` paraméterrel, az `--allow-pending` elhagyásával. Jóváhagyás csak minden kötelező kapu teljesülésekor lehetséges.

### M6 – WORLD SHARDS integráció

Állapot: adatátadó adapter és opcionális kiadványrovat bekötve; Supabase-adatbázisba írás nincs.

- [x] AGORA napi tartalom egyetlen `shard_content_items`-kompatibilis rekordba rendezése.
- [x] Két hír, négy történelmi személyiség és a hozzájuk tartozó négy vélemény átadása.
- [x] Eredeti cikkhivatkozások és szerkesztői QA-metaadatok megőrzése.
- [x] Az `agora` rovat opcionális szekcióként bekerült a WORLD SHARDS kiadványépítőbe.
- [x] Ha nincs AGORA-jelölt, a meglévő napi kiadvány összeállítása változatlanul működik.
- [x] Az AGORA nem módosítja a kötelező rovatok minimális darabszámát.
- [x] Nincs automatikus Supabase-írás, feldolgozás vagy publikálás.
- [ ] Jóváhagyott JSON-rekord kézi/importfolyamaton keresztüli felvétele a `shard_content_items` táblába.
- [ ] A teljes napi kiadványban a megjelenés és a forráshivatkozások vizuális ellenőrzése.

Export (csak jóváhagyott QA-jelentéssel):
`python agora_world_shards_adapter.py --input agora_candidates.json --editorial agora_editorial.json --qa agora_qa_report.json --edition-date YYYY-MM-DD --output agora_shard_content_item.json`

Az adapter nem kapcsolódik a Supabase-hez. A rekordot csak a jóváhagyás után szabad a `shard_content_items` táblába importálni. A kiadványépítő az `agora` szekciót opcionálisan veszi fel; a többi rovat működéséhez nem szükséges AGORA-tartalom.

### M7 – Próbaüzem
- Legalább 14 napos belső próba.
- Napi két hír és négy vélemény, valamint a relevanciakapuk teljességének ellenőrzése.
- Forrásminőség, relevancia, változatosság és stabilitás mérése.
- Csak sikeres próba után automatikus napi publikálás.

## 8. Első fejlesztési feladat

Az M1 első lépése a magyar és nemzetközi RSS-források jegyzékének összeállítása. Minden feednél ellenőrizni kell:
- elérhetőség;
- frissítési gyakoriság;
- eredeti cikk URL-jének megléte;
- publikálási idő megléte;
- stabil RSS/XML szerkezet;
- felhasználási feltételek és attribúció.

Ezután készül az önálló, tesztelhető RSS-gyűjtő modul. A meglévő kiadási és publikálási workflow csak a későbbi integrációs mérföldkőben módosul.


### M4.2 – Gemini történelmi vélemény- és relevanciamotor

Állapot: első implementáció elkészült, offline tesztelés alatt; élő API-próba és szerkesztői benchmark szükséges.

- [x] Egyetlen, konfigurálható Gemini-modell két elkülönített szerepkörrel.
- [x] Hírspecifikus, katalógusalapú előszűrés 5–8 jelöltre.
- [x] Minden jelölt külön, indoklással ellátott relevanciavizsgálata.
- [x] Két végső személy csak akkor választható, ha mindkettő átmegy a relevanciakapunk.
- [x] Személyenként külön modellhívás: konkrét vélemény, nem történelmi szerepjáték vagy általános nézőpontleírás.
- [x] Strukturált JSON-kimenet és szigorú sémaellenőrzés.
- [x] Ismeretlen személyazonosító, duplikáció, nem engedélyezett történeti forrás és szó szerinti idézet elutasítása.
- [x] Átmeneti API-hibák korlátozott újrapróbálkozása.
- [x] Modellazonosító környezeti változóból cserélhető; alapértelmezés: `gemini-3.8-flash`.
- [x] A kiválasztási indoklás belső adat, a WORLD SHARDS publikációs rekord nem tartalmazza.
- [ ] Élő AI API-hívás és 2 híren / 4 személyen végzett teljes próba.
- [ ] A történeti források teljes szövegének vagy releváns kivonatainak betöltése; jelenleg a katalógus dokumentált alapelvei és bibliográfiai hivatkozásai kerülnek a modell elé.
- [ ] Szerkesztői benchmark a személyiségkövetkezetesség, a történeti állítások és a magyar nyelvi minőség ellenőrzésére.

A Gemini-kulcsot a GitHub repository Actions secrets között `GEMINI_API_KEY` néven kell tárolni. A kulcsot soha nem szabad a kódba, workflow-fájlba vagy artifactba írni.

A napi előnézeti workflow 23:00 UTC-kor (téli időszámításkor 00:00 Budapest) indul. Ez kizárólag előnézetet és emberi ellenőrzési sablont készít; nem hagy jóvá és nem publikál automatikusan. A publikációs kapu továbbra is az M5 emberi ellenőrzéséhez kötött.


### M4.3 – Kétlépcsős személyválasztás és vészhelyzeti működés

- Első AI-feladat: 5–8 lehetséges személy kiválasztása a 111 fős, bővített katalógusból.
- Második, független AI-feladat: minden jelölt külön relevanciavizsgálata. Kötelező megnevezni a hír konkrét elemét, a dokumentált profilkapcsolatot és az egyedi véleményirányt.
- A relevanciakapu minden jelöltre köteles választ adni. A végső két személy csak a pozitív, konkrét indoklással alátámasztott jelöltek közül választható.
- Ha nincs két megfelelő személy, az adott AGORA-rész kimarad; a rendszer nem helyettesíti tetszőleges vagy ismétlődő szereplőkkel.
- Normál működésben a két személy saját, hírhez kötött véleményt mond. Nem írnak történelmi szerepjátékot, és nem kapnak háromrészes, általános nézőpont-esszét.
- Vészhelyzeti vélemény csak a már relevancián átment két személyre készülhet. Ez a mód kizárólag akkor aktiválódik, ha a normál véleménygenerálás hibázik. A tartalék a relevanciakapuban rögzített konkrét hírkapcsolatot és véleményirányt használja fel, és egyértelműen hipotetikus rekonstrukcióként jelöli.
- A relevanciavizsgálat hibája nem indít vészhelyzeti személyválasztást. Ilyenkor a rovat kimarad.
- A nemzetközi AGORA magyar fordítása kötelező; hiányos fordítás esetén az angol eredeti nem kerülhet a magyar kiadásba.
