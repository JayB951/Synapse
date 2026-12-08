# AGORA – aktuális megvalósítási és minőségspecifikáció

Állapot: működő WORLD SHARDS-rovat; a dokumentum a 2026-12-08-i kód- és termékellenőrzés alapján frissítve  
Projekt: WORLD SHARDS / SYNAPSE  
Normatív termékszabály: WORLD_SHARDS_CURRENT_SPEC.md

> Ez a dokumentum az aktuális implementációt írja le. Emberi jóváhagyás nem kötelező; hírenként két független hírforrás ellenőrzése viszont kötelező, miközben a publikált cikkben csak egy hivatkozás jelenik meg.

## 1. Napi tartalmi szerkezet

Az AGORA naponta két hírt dolgoz fel:
- egy magyarországi / magyar vonatkozású hírt;
- egy nemzetközi hírt.

Mindkét hírhez pontosan két, az adott eseményhez érdemben kapcsolódó történelmi személyiség tartozik. A napi kimenet tehát:
- 2 hír;
- 4 különböző történelmi személy;
- 4 önálló, hírspecifikus vélemény.

Mindegyik vélemény legalább négy összetett mondatból áll, karakteres és történetileg megalapozott. Személyenként egy, az adott hírhez kapcsolódó provokatív kérdés szükséges. A két személy egymással is vitázik; a vita nem általános, hanem a konkrét hír állításaira és döntéseire reagál.

A nemzetközi hír magyar nyelvű változata kötelező. Angol forrásszöveg nem jelenhet meg magyar fordítás helyett.

## 2. Hírforrás és hivatkozás

- Hírenként legalább két, egymástól független kiadótól származó, külön eredeti cikk-URL-lel rendelkező forrás szükséges.
- A két forrásnak ugyanazt a konkrét eseményt kell alátámasztania; egy kiadó több URL-je nem számít két független forrásnak.
- A publikált cikkben pontosan egy forráshivatkozás jelenik meg. A második ellenőrzött forrás kizárólag belső bizonyítékmetaadatként marad meg.
- A megjelenített hivatkozás az eredeti cikkre mutat, nem RSS- vagy API-végpontra.
- Ha a korábban elfogadott hírhez a tárolt rekord nem őriz két forrásbizonyítékot, az automatizálás ugyanazt az elfogadott eseményazonosítót keresi vissza az RSS-források között; nem választhat helyette másik hírt.
- A forráslink nem helyettesíti a történelmi személyek állításainak háttérkutatását; a történelmi alap és a hír tényforrása külön kezelendő.
- A bizonytalan vagy fejlődő esemény bizonytalanságát meg kell őrizni; feltételezés nem jelenhet meg bizonyított tényként.

A hírválasztásban nincs politikai kiegyensúlyozási kvóta, bal–jobb arány vagy kötelező kormány–ellenzék-egyensúly. A hírérték, az aktualitás, a közérdekűség és az ellenőrizhetőség az irányadó.

## 3. Történelmi személyek kiválasztása

- A személyválasztó az eseményhez való konkrét gondolati, szakmai vagy történelmi relevanciát vizsgálja.
- A kiválasztás belső indoklása nem jelenik meg a publikus cikkben.
- A napi négy személynek egymástól különbözőnek kell lennie.
- A három megelőző AGORA-kiadás szereplőivel való ismétlődést ki kell zárni, amennyiben a katalógus és az alkalmas jelöltek ezt lehetővé teszik.
- Ha nincs két érdemben releváns személy, nem szabad tetszőleges szereplővel feltölteni a helyet.
- A történelmi személynek nem tulajdonítható kitalált, szó szerinti idézet.
- A mai eseményre adott álláspont rekonstruált, hipotetikus értelmezés; nem állítható, hogy az illető ténylegesen véleményt mondott a mai eseményről.

## 4. Vélemény- és vitagenerálás

A vélemény:
- a hír konkrét döntésére, szereplőire, érdekeire és várható következményeire reagál;
- tükrözi a történelmi személy dokumentált alapelveit és gondolkodásmódját;
- nem általános világnézeti esszé;
- nem száraz, egymástól független összefoglaló;
- tartalmaz egy egyedi, hírspecifikus provokatív kérdést.

A vita a két szereplő konkrét nézetkülönbségére épül. A szereplők nem használhatják a másik személynek tulajdonított, nem igazolt idézetet. A generált szövegnek világosan el kell különítenie a dokumentált történelmi tényt és a mai eseményre adott hipotetikus rekonstrukciót.

## 5. AI-szolgáltatói működés

Az AGORA külön motorral fut, de a WORLD SHARDS közös szolgáltatói készletét használja:
1. Gemini elsődleges modell;
2. Gemini tartalékmodell;
3. Cloudflare Workers AI;
4. Groq.

A Cloudflare napi keretének kimerülését a HTTP 4006 hibakód és a napi kvótát jelző válaszszövegek alapján is fel kell ismerni. A napi kvótakimerülés esetén a Cloudflare az adott budapesti naptári napon kihagyandó, és a Groq következik.

Minden tényleges API-próbálkozás külön tokenmérési esemény. A sikertelen szolgáltatói hívás, a retry és a JSON-validációs újrapróbálkozás is külön esemény. Ha a szolgáltató nem ad tokenhasználati adatot, a mérés ismeretlenként jelölendő; becsült érték nem tüntethető fel mért adatként.

## 6. Minőségkapuk

Az AGORA három, egymástól elkülönített minőségellenőrzési szintet használ:

1. **Determinista szerkesztői kapu:** a két hír, a nyelv, a személyek száma és egyedisége, hírenként két független forrás és két külön URL, az egyetlen megjelenített hivatkozás, a vélemények, a kérdések, a vita és a kötelező mezők szerkezetét ellenőrzi.
2. **Független szemantikai bírálat:** a két AGORA-blokk tartalmi relevanciáját és a vélemények hírhez való kötődését vizsgálja.
3. **Offline exportkapu:** a publikációra előkészített két rekordot ellenőrzi. Külön validálja a pontosan egy megjelenített hivatkozást és a belső metaadatban megőrzött két független forrás bizonyítékát. Hibás vagy hiányos export nem publikálható.

A szemantikai bírálat kezelése:
- Ha a bírálat ténylegesen lefut és elutasít (approved=false), az AGORA blokkol.
- Ha a Gemini, Cloudflare AI és Groq egyike sem tudja elvégezni a bírálatot, de a determinisztikus QA minden kötelező ellenőrzése sikeres, a kiadás publikálható.
- Ebben az esetben a szemantikai állapot unknown; nem tüntethető fel sikeres bírálatként.
- A determinisztikus szerkesztői és a szemantikai eredmény külön strukturált WatchDog-esemény.

A publikáció után külön audit ellenőrzi, hogy a két AGORA-rekord és a forráshivatkozások a tényleges kiadásban is megjelentek-e. Az AGORA a napi kiadásban egyetlen logikai rovat, noha két tartalmi blokkja van.

## 7. WORLD SHARDS-integráció és megjelenítés

- A Magyar AGORA és a World AGORA a kiadás legelején, két hasábban jelenik meg.
- Mindkét blokk egy-egy hír és két történelmi személy véleményét tartalmazza.
- A két AGORA-adatbázisrekord a jelenlegi sémában a research_frontier adatbázis-rovatkód alatt szerepel, MAGYAR AGORA és WORLD AGORA editor note megkülönböztetéssel.
- A két blokk együtt egy logikai rovatként számít a publikációs küszöbben és a tokenelszámolásban.
- Az AGORA hibája egy hibás logikai rovatnak számít, nem kettőnek.
- A kézi rovat-helyreállítás a két AGORA-blokkot együtt kezeli.

## 8. Fő kód- és tesztforrások

- agora_automation.py – napi automatizálás és a hírek/kommentárok összeállítása.
- agora_gemini_engine.py – AGORA-specifikus Gemini/Cloudflare/Groq motor.
- agora_quality_gate.py – determinisztikus szerkesztői és szemantikai minőségkapuk.
- agora_export_quality_gate.py – publikációs exportellenőrzés.
- tests/ AGORA-tesztjei – szerkesztői, szemantikai, export- és szolgáltatói kiesési regressziók.

A kanonikus termék- és működési szabályokat a WORLD_SHARDS_CURRENT_SPEC.md tartalmazza. E dokumentum változásakor a két dokumentumot együtt kell frissíteni; ellentmondás esetén a kanonikus specifikáció az irányadó.
