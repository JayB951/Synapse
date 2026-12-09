# AGORA – aktuális megvalósítási és minőségspecifikáció

Állapot: működő WORLD SHARDS-rovat; a dokumentum a 2026-12-09-i kód- és termékaudit alapján frissítve  
Projekt: WORLD SHARDS / SYNAPSE  
Normatív termékszabály: WORLD_SHARDS_CURRENT_SPEC.md

> Ez a dokumentum az AGORA implementációs melléklete, nem önálló termékszerződés. A teljes projekt normatív követelményeit és az elfogadási állapotot a WORLD_SHARDS_CURRENT_SPEC.md tartalmazza; ellentmondás esetén az a mérvadó. Hírenként pontosan egy ellenőrzött hírforrás szükséges, és a publikált cikkben pontosan ennek az egy forrásnak a hivatkozása jelenik meg.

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

- Hírenként pontosan egy ellenőrzött forrás szükséges: egy azonosítható kiadó és az adott hír eredeti cikkének egy érvényes URL-je.
- A publikált cikkben pontosan egy hivatkozás jelenik meg, és ez ugyanarra az egy ellenőrzött forrásra mutat.
- Ha az RSS-eseménycsoportban több jelölt cikk szerepel, a rendszer a legfrissebb, érvényes kiadóval és eredeti URL-lel rendelkező cikket választja ki. A többi RSS-jelölt nem válik további forrássá, nem kerül a cikkbe, és nem ad rangsorolási előnyt.
- Második forrás ellenőrzése, második URL tárolása, többforrásos megerősítés vagy ilyen feltételhez kötött minőségkapu nem követelmény.
- A megjelenített hivatkozás az eredeti cikkre mutat, nem RSS- vagy API-végpontra.
- Ha a korábban elfogadott hír újrageneráláskor felhasználásra kerül, a tárolt egyetlen elfogadott forrást változatlanul meg kell őrizni; nem kell új forrásokat keresni, és nem szabad másik hírt választani.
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

A Gemini, Cloudflare Workers AI és Groq ugyanazt a műveletspecifikus JSON-válaszsémát kapja meg; a fallback szolgáltató nem dolgozhat eltérő vagy implicit mezőszerződés alapján. A válasz a következő lépés előtt minden kötelező mezőre és beágyazott objektumra validálódik. Hiányzó mező esetén a rendszer a következő szolgáltatóra lép, de ugyanarra a hibás kérésre nem indít második Groq-hívást, ha a Groq már részt vett a provider-láncban. A fordítás és az attól különálló fordítás-QA önálló művelet, mindkettő külön szolgáltatói hívást és telemetriaeseményt kaphat. A fordítás csak akkor fogadható el, ha teljes, és a független nyelvi/tényhűségi QA mind a négy feltétele igaz; ha ez nem teljesül, az AGORA blokkol. Nyers idegen nyelvű forrás nem helyettesítheti a magyar fordítást.

A 2026-12-09-i teljes audit egy korábbi, ac2cebb commiton futott kézi helyreállításban hiányos fordítást talált. A jelenlegi main kód már tartalmazza a Groq fordítási és ellenőrzési tartalékot; ennek tényleges éles sikerét a következő AGORA-kiadásnak kell igazolnia.

Minden tényleges API-próbálkozás külön tokenmérési esemény. A sikertelen szolgáltatói hívás, a retry és a JSON-validációs újrapróbálkozás is külön esemény. Ha a szolgáltató nem ad tokenhasználati adatot, a mérés ismeretlenként jelölendő; becsült érték nem tüntethető fel mért adatként.



### 5.1 Egységes provider-válaszszerződés és regressziós tanulság

A 2026-12-09-i éles helyreállítás feltárta, hogy a vélemény promptja `position` mezőt kért, miközben a Gemini `responseSchema` egy régi `sections` objektumot írt elő. A Cloudflare és Groq fallback promptja pedig nem kapta meg a Gemini strukturált válaszsémáját. Ezért a szolgáltatók ugyanarra a műveletre eltérő JSON-szerződés szerint válaszolhattak.

A javított szerződés:
- a normál napi workflow és a kézi rovat-helyreállítás ugyanazt a Gemini elsődleges modellt (`gemini-3.8-flash`) és tartalékmodellt (`gemini-3.5-flash-lite`) állítja be; a helyreállítási workflow korábban csak az API-kulcsot adta át, ezért kimaradt a Gemini második modellje;
- a véleménygenerálás sémája közvetlenül a fogyasztott `position`, `provocative_question`, `evidence_notes`, `source_titles`, `historical_disclosure` és `direct_quote_used` mezőket írja elő;
- a Gemini, Cloudflare és Groq ugyanazt a sémát kapja meg, és a kliens minden provider-választ validál a kötelező mezők és a beágyazott típusok szerint;
- a hiányos Cloudflare-válasz Groq-failovert indít; a hiányos Groq-válasz hibának számít, nem alakítható publikálható tartalommá;
- egyetlen provider-hívás sem tekinthető elfogadottnak pusztán attól, hogy szintaktikailag érvényes JSON-t adott;
- a helyi determinisztikus vélemény-, kérdés- vagy VITA-pótlás továbbra sem publikálható.

A regressziós teszteknek külön ellenőrizniük kell a Gemini-séma és a fogyasztott mezők azonosságát, a fallback promptban megjelenő sémát, a beágyazott kötelező mezők validációját és a Groq-duplikáció elkerülését.

## 6. Minőségkapuk

Az AGORA három, egymástól elkülönített minőségellenőrzési szintet használ:

1. **Determinista szerkesztői kapu:** a két hír, a nyelv, a személyek száma és egyedisége, hírenként egy ellenőrizhető forrás és az ugyanarra mutató egyetlen hivatkozás, a vélemények, a kérdések, a vita és a kötelező mezők szerkezetét ellenőrzi.
2. **Független szemantikai bírálat:** a két AGORA-blokk tartalmi relevanciáját és a vélemények hírhez való kötődését vizsgálja.
3. **Offline exportkapu:** a publikációra előkészített két rekordot ellenőrzi. Külön validálja, hogy a belső forrásrekord és a publikált hivatkozás is pontosan ugyanazt az egy ellenőrzött forrást tartalmazza. Hibás vagy hiányos export nem publikálható.

A determinisztikus kapu további, tartalmi integritási feltételei:
- A négy vélemény mindegyike a saját kiválasztott személyazonosítójához és a saját hír eseményazonosítójához tartozik.
- A két személy álláspontja egy blokkon belül tartalmilag különbözik; a pusztán névvel megkülönböztetett, azonos vagy közel azonos szöveg nem fogadható el.
- A négy provokatív kérdés egymástól különbözik, és az adott személy tényleges érveléséhez kapcsolódik.
- A VITA legalább két érdemi tartalmi elemmel kapcsolódik mindkét állásponthoz; egyetlen általános szó vagy puszta kontrasztkötőszó nem elegendő.
- A helyi, determinisztikus sablonpótlás (deterministic_fallback, deterministic_question_fallback, deterministic_verdict_fallback) nem tekinthető AI-szolgáltatói failovernek és nem publikálható. A Gemini → Cloudflare → Groq szolgáltatói lánc bármelyikén ténylegesen elkészült, teljes tartalom továbbra is elfogadható, ha minden kapun átmegy.
- A nemzetközi hír eredeti szövegét megőrző, de le nem fordító source_preserving_fallback nem magyar fordítás; nem helyettesítheti a teljes, függetlenül ellenőrzött fordítást.

A szemantikai bírálat kezelése:
- Ha a bírálat ténylegesen lefut és elutasít (approved=false), az AGORA blokkol.
- Ha a Gemini, Cloudflare AI és Groq egyike sem tudja elvégezni a bírálatot, de a determinisztikus QA minden kötelező ellenőrzése sikeres, a kiadás publikálható.
- Ebben az esetben a szemantikai állapot unknown; nem tüntethető fel sikeres bírálatként.
- A determinisztikus szerkesztői és a szemantikai eredmény külön strukturált WatchDog-esemény.

A publikáció után külön audit ellenőrzi, hogy a két AGORA-rekord és mindkét rekord egyetlen forráshivatkozása a tényleges kiadásban is megjelent-e. Az AGORA a napi kiadásban egyetlen logikai rovat, noha két tartalmi blokkja van.

### 6.1 A 2026-12-09-i éles futás tanulságai

A 48336470004 azonosítójú AGORA-helyreállítási futásban a Gemini többször timeout/503 hibát adott, a Cloudflare és a Groq pedig több alkalommal érvényes JSON-t, de üres véleménymezőt szolgáltatott. A motor helyi vélemény- és VITA-pótlásra váltott; a nemzetközi hír teljes magyar fordítása sem készült el, ezért a mentés helyesen blokkolódott.

A PR #77 javítási szerződése:
- A helyi determinisztikus vélemény-, kérdés- és VITA-pótlás nem publikálható; a valódi Gemini/Cloudflare/Groq tartalékmodell-kimenet továbbra is használható, ha teljesíti a minőségi kapukat.
- A személy- és eseményazonosság, a két álláspont különbözősége, a négy kérdés egyedisége és a VITA mindkét érvhez való érdemi kapcsolódása külön determinisztikus ellenőrzést kap.
- A source_preserving_fallback nem fordítás, ezért nem fogadható el magyar nemzetközi hírként.
- Ha a provider lánc már Groq-választ adott, egy újabb, azonos Groq-kérés nem ismételhető meg pusztán azért, mert a tartalommező üres.
- Ha a provider lánc nem tud teljes és minőségileg elfogadható tartalmat adni, az AGORA blokkol; a többi elfogadott rovatot nem generálja újra.

A javítás csak PR-ágon fut; merge előtt a teljes AGORA és Reliability Regression tesztcsomagnak sikeresnek kell lennie. Production DB/Edge Function változtatás nem része ennek a módosításnak.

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
