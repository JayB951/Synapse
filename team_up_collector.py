"""Deterministic, zero-AI-token Team UP daily squad-building challenge.

The catalog is intentionally franchise/continuity-scoped: characters and the
threat in one challenge always belong to the same fictional universe.
"""
from __future__ import annotations

import logging
import os
from copy import deepcopy
from datetime import date, datetime
from zoneinfo import ZoneInfo

from resilient_storage import create_resilient_client
from edition_schedule import edition_manifest

LOGGER = logging.getLogger("world-shards-team-up")
TIMEZONE = ZoneInfo("Europe/Budapest")
TOKEN_BUDGET = 10
TEAM_SIZE = 5
# The next Team UP slot after the feature rollout starts the universe cycle at Pokémon.
TEAM_UP_EPOCH = date(2026, 12, 11)
TIER_DESCRIPTIONS = {
    1: "Korlátozott közvetlen erő; szaktudással, eszközzel vagy helyzeti előnnyel lehet hasznos.",
    2: "Hasznos képesség vagy taktikai szerep, de jelentős korlátokkal.",
    3: "Erős, sokoldalú szereplő, aki többféle helyzetben bevethető.",
    4: "Rendkívüli képességű vagy kiemelkedő harci potenciállal rendelkező szereplő.",
    5: "Az univerzum csúcskategóriájába tartozó erő; önmagában is meghatározó tényező.",
}
CHALLENGE_VARIANTS = (
    {"id": "rescue", "label": "Mentés és evakuálás",
     "focus": "A fenyegetés közben civileket és veszélyeztetett szövetségeseket is biztonságba kell juttatni."},
    {"id": "defense", "label": "Védelmi vonal",
     "focus": "Egy kritikus helyszínt kell megtartani, miközben a fenyegetés több irányból közelít."},
    {"id": "containment", "label": "A láncreakció megállítása",
     "focus": "A fenyegetést tápláló rendszert vagy folyamatot kell megállítani, mielőtt visszafordíthatatlanná válik."},
    {"id": "two-fronts", "label": "Kétfrontos válság",
     "focus": "A csapatnak két, egymással párhuzamosan zajló kritikus feladatot kell megoldania."},
)


def _characters(tier_5, tier_4, tier_3, tier_2, tier_1):
    """Keep the 15-person draft pool balanced: exactly three characters per tier."""
    return [
        {"name": name, "tokens": tier}
        for tier, names in (
            (5, tier_5), (4, tier_4), (3, tier_3), (2, tier_2), (1, tier_1)
        )
        for name in names
    ]


UNIVERSES = (
    {
        "id": "pokemon-kanto-151",
        "franchise": "Pokémon",
        "label": "Pokémon – Kanto",
        "continuity": "Az első generáció eredeti 151 Pokémonja",
        "characters": _characters(
            ["Mewtwo", "Mew", "Dragonite"],
            ["Articuno", "Zapdos", "Moltres"],
            ["Alakazam", "Gengar", "Gyarados"],
            ["Charizard", "Blastoise", "Venusaur"],
            ["Pikachu", "Machamp", "Lapras"],
        ),
        "threats": [
            {"id": "team-rocket", "name": "Giovanni és a Team Rocket", "kind": "Főellenség",
             "description": "A Team Rocket egy kísérleti energiaközponttal akarja átvenni Kanto irányítását. A rendszer túlterhelése egész városokat veszélyeztet, miközben a szervezet a Pokémonokat is fegyverként használná.",
             "mission": "Állítsátok meg a Team Rocket tervét, védjétek meg a civileket, és akadályozzátok meg az energiaközpont összeomlását."},
            {"id": "cinnabar-eruption", "name": "A Cinnabar-sziget vulkáni krízise", "kind": "Elemi katasztrófa",
             "description": "A Cinnabar-sziget vulkáni rendszere váratlanul aktiválódik. A láva elvágja a kikötőt, a hamufelhő veszélyezteti a környező élővilágot, a föld alatti járatokban pedig emberek rekedtek.",
             "mission": "Mentsétek ki a szigeten rekedteket, tereljétek el a veszélyt, és akadályozzátok meg a katasztrófa továbbterjedését."},
            {"id": "power-plant-overload", "name": "A Kanto Erőmű láncreakciója", "kind": "Elemi katasztrófa",
             "description": "Az erőmű energiahálózata instabillá válik. A túlterhelés elektromos viharokat indít el, és több város energiaellátása perceken belül megszűnhet.",
             "mission": "Stabilizáljátok az erőművet, védjétek meg a környező településeket, és találjatok módot a láncreakció megállítására."},
        ],
    },
    {
        "id": "dragon-ball-z",
        "franchise": "Dragon Ball",
        "label": "Dragon Ball Z",
        "continuity": "A Dragon Ball Z fő történeti folyama",
        "characters": _characters(
            ["Goku", "Vegeta", "Gohan"],
            ["Piccolo", "Future Trunks", "Android 17"],
            ["Android 18", "Krillin", "Tien Shinhan"],
            ["Yamcha", "Master Roshi", "Chiaotzu"],
            ["Bulma", "Yajirobe", "Oolong"],
        ),
        "threats": [
            {"id": "frieza", "name": "Frieza visszatérése", "kind": "Főellenség",
             "description": "Frieza új hadsereggel tér vissza, és ezúttal nem pusztán a Földet akarja meghódítani: a bolygókat összekötő utánpótlási útvonalakat is el akarja vágni.",
             "mission": "Védjétek meg a bolygót, akadályozzátok meg Frieza hadjáratát, és óvjátok meg a civil lakosságot."},
            {"id": "cell", "name": "Cell tökéletes terve", "kind": "Főellenség",
             "description": "Cell egy nagyváros energiaforrásait használja fel, miközben a lakosságot evakuálni kell. A fenyegetés gyorsan növekszik, és a hagyományos védelem nem tartja fel.",
             "mission": "Állítsátok meg Cell tervét, miközben a város lakóit biztonságba juttatjátok."},
            {"id": "majin-buu", "name": "Majin Buu elszabadulása", "kind": "Főellenség",
             "description": "Majin Buu kiszámíthatatlan pusztítással fenyegeti a bolygót. A közvetlen összecsapás mellett a túlélők védelme és a károk korlátozása is kritikus.",
             "mission": "Állítsátok meg a pusztítást, és biztosítsatok menedéket a veszélyeztetett lakosságnak."},
        ],
    },
    {
        "id": "transformers-generation-one",
        "franchise": "Transformers",
        "label": "Transformers – Generation 1",
        "continuity": "Generation 1 animációs univerzum",
        "characters": _characters(
            ["Optimus Prime", "Grimlock", "Omega Supreme"],
            ["Ultra Magnus", "Jetfire", "Arcee"],
            ["Ironhide", "Jazz", "Bumblebee"],
            ["Ratchet", "Prowl", "Wheeljack"],
            ["Spike Witwicky", "Sparkplug Witwicky", "Chip Chase"],
        ),
        "threats": [
            {"id": "megatron", "name": "Megatron és a Decepticonok", "kind": "Főellenség",
             "description": "Megatron megszerezte egy földi energiahálózat vezérlőmagját. Ha sikerül Cybertron technológiájával összekapcsolnia, a bolygó teljes energiaellátása fegyverré válhat.",
             "mission": "Állítsátok meg Megatront, szerezzétek vissza a vezérlőmagot, és védjétek meg a Föld infrastruktúráját."},
            {"id": "unicron", "name": "Unicron közeledése", "kind": "Kozmikus fenyegetés",
             "description": "Unicron pályára állt egy lakott bolygó felé. A bolygó védelmi rendszerei nem erre a méretű fenyegetésre készültek.",
             "mission": "Hárítsátok el a bolygópusztító fenyegetést, és mentsetek ki mindenkit, akit a közeledés veszélyeztet."},
            {"id": "cybertron-core", "name": "Cybertron energiamagjának összeomlása", "kind": "Elemi katasztrófa",
             "description": "Cybertron energiamagja instabillá vált. A bolygó felszíne szétesik, a városok energiaellátása megszakad, és a láncreakció az egész bolygót elpusztíthatja.",
             "mission": "Stabilizáljátok az energiamagot, és mentsétek meg Cybertron lakóit."},
        ],
    },
    {
        "id": "dc-prime-earth",
        "franchise": "DC Comics",
        "label": "DC Comics",
        "continuity": "Prime Earth képregényes folytonosság",
        "characters": _characters(
            ["Superman", "Wonder Woman", "Martian Manhunter"],
            ["The Flash (Barry Allen)", "Green Lantern (Hal Jordan)", "Shazam"],
            ["Aquaman", "Cyborg", "Green Arrow"],
            ["Batman", "Nightwing", "Black Canary"],
            ["Robin (Tim Drake)", "Alfred Pennyworth", "Jimmy Olsen"],
        ),
        "threats": [
            {"id": "darkseid", "name": "Darkseid inváziója", "kind": "Főellenség",
             "description": "Darkseid erői egy Mother Box segítségével hídfőt nyitottak a Földön. A portál terjed, a városok kommunikációja akadozik, és a civil lakosság evakuálása még nem fejeződött be.",
             "mission": "Zárjátok le a hídfőt, állítsátok meg az inváziót, és védjétek meg a menekülőket."},
            {"id": "brainiac", "name": "Brainiac gyűjtőexpedíciója", "kind": "Főellenség",
             "description": "Brainiac megkezdte egy nagyváros digitalizálását és elszállítását. A városrészek eltűnnek, miközben a rendszer védelmi drónjai minden beavatkozást támadásnak tekintenek.",
             "mission": "Állítsátok le a város elrablását, és mentsétek ki a lakókat a digitalizálás előtt."},
            {"id": "anti-monitor", "name": "Az Anti-Monitor antianyag-hulláma", "kind": "Kozmikus katasztrófa",
             "description": "Antianyag-hullám közelít a Föld felé, és a hagyományos védelmi rendszerek nem képesek feltartóztatni.",
             "mission": "Hárítsátok el az antianyag-fenyegetést, és biztosítsátok a bolygó túlélését."},
        ],
    },
    {
        "id": "marvel-earth-616",
        "franchise": "Marvel",
        "label": "Marvel – Earth-616",
        "continuity": "A fő Earth-616 képregényes folytonosság",
        "characters": _characters(
            ["Thor", "Hulk", "Scarlet Witch"],
            ["Doctor Strange", "Captain Marvel", "Silver Surfer"],
            ["Iron Man", "Spider-Man", "Vision"],
            ["Black Widow", "Hawkeye", "Falcon"],
            ["Daredevil", "Nick Fury", "Phil Coulson"],
        ),
        "threats": [
            {"id": "thanos", "name": "Thanos és a Végtelen Kövek", "kind": "Főellenség",
             "description": "Thanos megszerezte a Végtelen Kövek egy részét, és egy kozmikus esemény előkészítésén dolgozik. A fenyegetés egyszerre érinti a Földet és a környező dimenziókat.",
             "mission": "Akadályozzátok meg Thanos tervét, és védjétek meg a Földet a kozmikus következményektől."},
            {"id": "galactus", "name": "Galactus érkezése", "kind": "Kozmikus fenyegetés",
             "description": "Galactus a Föld felé tart, és a bolygó energia- és életjelei felkeltették az érdeklődését. Az idő kevés, a pánik pedig gyorsan terjed.",
             "mission": "Találjatok módot a bolygó megmentésére, és védjétek meg a lakosságot a közeledő pusztulástól."},
            {"id": "annihilation-wave", "name": "Az Annihilation Wave", "kind": "Kozmikus invázió",
             "description": "Az Annihilation Wave áttörte a galaktikus védelmi vonalat. A támadás következő célpontja egy sűrűn lakott bolygórendszer.",
             "mission": "Tartsátok fel az inváziót, biztosítsatok menekülési útvonalat, és akadályozzátok meg a rendszer összeomlását."},
        ],
    },
    {
        "id": "cartoon-network-ben-10",
        "franchise": "Cartoon Network",
        "label": "Cartoon Network – Ben 10",
        "continuity": "Ben 10 fő animációs folytonosság; más Cartoon Network-sorozatok karakterei nem keverhetők bele",
        "characters": _characters(
            ["Alien X", "Way Big", "Atomix"],
            ["Clockwork", "Feedback", "Humungousaur"],
            ["Diamondhead", "Big Chill", "Swampfire"],
            ["Four Arms", "XLR8", "Upgrade"],
            ["Gwen Tennyson", "Max Tennyson", "Cooper Daniels"],
        ),
        "threats": [
            {"id": "vilgax", "name": "Vilgax inváziója", "kind": "Főellenség",
             "description": "Vilgax egy idegen hadiflottával megközelítette a Földet, és az Omnitrix megszerzésére készül. A támadás több várost egyszerre fenyeget.",
             "mission": "Állítsátok meg Vilgax invázióját, védjétek meg az Omnitrixet, és mentsétek a civileket."},
            {"id": "dagon", "name": "Dagon dimenziókapuja", "kind": "Dimenziós fenyegetés",
             "description": "Dagon energiája repedéseket nyitott a dimenziók között. A kapukból ismeretlen lények törnek elő, és a jelenség gyorsan terjed.",
             "mission": "Zárjátok le a dimenziókapukat, és akadályozzátok meg Dagon átjutását."},
            {"id": "highbreed", "name": "A Highbreed invázió", "kind": "Főellenség",
             "description": "A Highbreed megkezdte a Föld terraformálását. A légkör összetétele változik, és a bolygó ökoszisztémája összeomlás felé tart.",
             "mission": "Állítsátok meg a terraformálást, és őrizzétek meg a Föld élhetőségét."},
        ],
    },
    {
        "id": "star-wars-canon",
        "franchise": "Star Wars",
        "label": "Star Wars",
        "continuity": "A fő galaktikus történet; a karakterek kánonbeli szereplők",
        "characters": _characters(
            ["Yoda", "Luke Skywalker", "Anakin Skywalker"],
            ["Obi-Wan Kenobi", "Mace Windu", "Ahsoka Tano"],
            ["Chewbacca", "Boba Fett", "Din Djarin"],
            ["Han Solo", "Leia Organa", "R2-D2"],
            ["C-3PO", "Jar Jar Binks", "Wicket W. Warrick"],
        ),
        "threats": [
            {"id": "palpatine", "name": "Palpatine és a Birodalom", "kind": "Főellenség",
             "description": "Palpatine egy új szuperfegyver bevetésére készül. A célpont egy lakott rendszer, a támadási ablak pedig hamarosan bezárul.",
             "mission": "Akadályozzátok meg a fegyver bevetését, és mentsétek meg a célrendszer lakóit."},
            {"id": "vader", "name": "Darth Vader hajtóvadászata", "kind": "Főellenség",
             "description": "Darth Vader egy menekülő konvoj nyomába eredt. A konvoj titkos adatokat és több száz civilt szállít, a hiperűr-útvonalak pedig sorra záródnak le.",
             "mission": "Juttassátok biztonságba a konvojt, és akadályozzátok meg, hogy Vader megszerezze az adatokat."},
            {"id": "starkiller", "name": "A Starkiller-rendszer energiaösszeomlása", "kind": "Kozmikus katasztrófa",
             "description": "Egy bolygópusztító fegyver energiaelvonó rendszere instabillá vált. A láncreakció több közeli bolygót is veszélyeztet.",
             "mission": "Állítsátok meg a láncreakciót, és akadályozzátok meg a környező bolygók pusztulását."},
        ],
    },
    {
        "id": "wizarding-world-book-canon",
        "franchise": "Harry Potter",
        "label": "Harry Potter",
        "continuity": "A Harry Potter-könyvek varázsvilága",
        "characters": _characters(
            ["Albus Dumbledore", "Merlin", "Salazar Slytherin"],
            ["Minerva McGalagony", "Perselus Piton", "Kingsley Shacklebolt"],
            ["Harry Potter", "Hermione Granger", "Sirius Black"],
            ["Ron Weasley", "Remus Lupin", "Nymphadora Tonks"],
            ["Neville Longbottom", "Luna Lovegood", "Rubeus Hagrid"],
        ),
        "threats": [
            {"id": "voldemort", "name": "Voldemort visszatérése", "kind": "Főellenség",
             "description": "Voldemort megkezdte a mágikus intézmények elfoglalását. A varázsvilág védelmi hálózata szétesik, és több közösség elszigetelődött.",
             "mission": "Akadályozzátok meg Voldemort hatalmának kiterjesztését, és védjétek meg az elszigetelt közösségeket."},
            {"id": "azkaban-breakout", "name": "Azkaban tömeges dementor-kitörése", "kind": "Mágikus fenyegetés",
             "description": "Azkaban védelmi rendszere összeomlott, és dementorok jutottak ki a börtönből. A ködös raj több település felé terjed, a lakosságot pánik fenyegeti.",
             "mission": "Állítsátok meg a dementorok terjedését, védjétek meg a veszélyeztetett közösségeket, és biztosítsátok a börtön újra lezárását."},
            {"id": "basilisk", "name": "A baziliszkusz a föld alatti járatokban", "kind": "Szörnyfenyegetés",
             "description": "Egy baziliszkusz szabadult el egy kiterjedt föld alatti járatrendszerben. A helyszín tele van csapdákkal, és a tekintete közvetlen életveszélyt jelent.",
             "mission": "Találjátok meg és állítsátok meg a baziliszkuszt, miközben kimenekítitek a járatokban rekedteket."},
        ],
    },
    {
        "id": "middle-earth-third-age",
        "franchise": "A Gyűrűk Ura",
        "label": "A Gyűrűk Ura – Középfölde",
        "continuity": "Középfölde harmadkora, Tolkien legendáriuma",
        "characters": _characters(
            ["Gandalf", "Galadriel", "Elrond"],
            ["Aragorn", "Glorfindel", "Treebeard"],
            ["Legolas", "Gimli", "Éowyn"],
            ["Boromir", "Faramir", "Samwise Gamgee"],
            ["Frodo Baggins", "Meriadoc Brandybuck", "Peregrin Took"],
        ),
        "threats": [
            {"id": "sauron", "name": "Sauron seregeinek támadása", "kind": "Főellenség",
             "description": "Sauron seregei több hágón át törnek előre, miközben a szabad népek erői szétszóródtak. A fővárosok és a menekülő utak egyszerre kerültek veszélybe.",
             "mission": "Tartsátok fel Sauron előrenyomulását, védjétek meg a menekülőket, és biztosítsatok időt a szövetségeseknek."},
            {"id": "balrog", "name": "A mélységből felébredő Balrog", "kind": "Ősi szörnyfenyegetés",
             "description": "Egy Balrog áttörte a mélybeli börtönét, és a hegyi járatokon át lakott területek felé tart. A menekülési útvonalak gyorsan beszűkülnek.",
             "mission": "Állítsátok meg a Balrogot, és juttassátok biztonságba a hegy alatt rekedt népeket."},
            {"id": "witch-king", "name": "A Boszorkánykirály ostroma", "kind": "Főellenség",
             "description": "A Boszorkánykirály serege ostrom alá vett egy kulcsfontosságú erődöt. A védők utánpótlása fogytán, a falak pedig már nem sokáig tartanak ki.",
             "mission": "Törjétek meg az ostromot, és biztosítsátok az erőd és a benne élők túlélését."},
        ],
    },
    {
        "id": "starcraft",
        "franchise": "StarCraft",
        "label": "StarCraft",
        "continuity": "A StarCraft és StarCraft II közös Koprulu-szektor története",
        "characters": _characters(
            ["Sarah Kerrigan", "Artanis", "Zeratul"],
            ["Jim Raynor", "Tassadar", "Fenix"],
            ["Nova Terra", "Vorazun", "Zagara"],
            ["Tychus Findlay", "Rory Swann", "Matt Horner"],
            ["Ariel Hanson", "Egon Stetmann", "Gabriel Tosh"],
        ),
        "threats": [
            {"id": "amon", "name": "Amon felemelkedése", "kind": "Kozmikus főellenség",
             "description": "Amon erői több szektorban egyszerre aktiváltak ősi technológiát. A zerg, protoss és terran erők közötti törékeny együttműködés összeomolhat.",
             "mission": "Állítsátok meg az ősi technológia aktiválását, és tartsátok fenn a szövetséget a három faj között."},
            {"id": "overmind", "name": "A Zerg Raj új hulláma", "kind": "Főellenség",
             "description": "Egy új Zerg Raj áttörte a védelmi vonalakat, és egy sűrűn lakott kolóniát fenyeget. A fertőzés gyorsabban terjed, mint a menekítés.",
             "mission": "Állítsátok meg a Rajt, és mentsétek ki a kolónia lakosságát."},
            {"id": "sector-collapse", "name": "A Koprulu-szektor térhálózatának összeomlása", "kind": "Technológiai katasztrófa",
             "description": "Egy protoss kapuhálózat és egy terran ugrópont egyszerre válik instabillá. A láncreakció egész rendszereket zárhat el egymástól.",
             "mission": "Stabilizáljátok a hálózatot, és akadályozzátok meg a kolóniák elszigetelődését."},
        ],
    },
    {
        "id": "warcraft",
        "franchise": "WarCraft",
        "label": "WarCraft – Azeroth",
        "continuity": "A Warcraft III és World of Warcraft közös Azeroth-univerzuma",
        "characters": _characters(
            ["Illidan Stormrage", "Malfurion Stormrage", "Thrall"],
            ["Jaina Proudmoore", "Tyrande Whisperwind", "Khadgar"],
            ["Uther the Lightbringer", "Anduin Wrynn", "Rexxar"],
            ["Valeera Sanguinar", "Muradin Bronzebeard", "Chen Stormstout"],
            ["Gamon", "Mankrik", "Hemet Nesingwary"],
        ),
        "threats": [
            {"id": "sargeras", "name": "Sargeras inváziója", "kind": "Kozmikus főellenség",
             "description": "A Lángoló Légió új kaput nyitott Azeroth felé. A démoni erők több fronton támadnak, miközben a kontinensek közötti összeköttetés megszakadóban van.",
             "mission": "Zárjátok le a kaput, állítsátok meg a démoni előrenyomulást, és védjétek meg Azeroth lakóit."},
            {"id": "lich-king", "name": "A Lich King hadjárata", "kind": "Főellenség",
             "description": "A Scourge seregei újra mozgásba lendültek, és egy nagyváros felé tartanak. A halottak száma minden órában növekszik.",
             "mission": "Állítsátok meg a Scourge-ot, és akadályozzátok meg, hogy a város élőhalott erőddé váljon."},
            {"id": "deathwing", "name": "Deathwing kataklizmája", "kind": "Elemi katasztrófa",
             "description": "Deathwing felbukkanása megrepesztette a földkérget. Vulkánok törnek ki, a tengerek visszahúzódnak, és egész régiók kerülnek közvetlen veszélybe.",
             "mission": "Mérsékeljétek a kataklizma hatását, mentsétek a lakosságot, és akadályozzátok meg Azeroth további szétszakadását."},
        ],
    },
    {
        "id": "star-trek-prime",
        "franchise": "Star Trek",
        "label": "Star Trek – Prime idővonal",
        "continuity": "A Star Trek Prime idővonalának sorozatai és filmjei",
        "characters": _characters(
            ["Q", "The Traveler", "Trelane"],
            ["Data", "Spock", "Seven of Nine"],
            ["Worf", "Odo", "T'Pol"],
            ["Jean-Luc Picard", "Kathryn Janeway", "Benjamin Sisko"],
            ["Geordi La Forge", "Miles O'Brien", "Neelix"],
        ),
        "threats": [
            {"id": "borg", "name": "A Borg Kollektíva inváziója", "kind": "Főellenség",
             "description": "A Borg Kollektíva egy új technológiával képes több csillagrendszer kommunikációját egyszerre megbénítani. A flotta egységei elszigetelődnek, és a civil hajók védtelenek maradnak.",
             "mission": "Akadályozzátok meg az asszimilációs hullámot, állítsátok helyre a kommunikációt, és védjétek meg a civil flottát."},
            {"id": "khan", "name": "Khan és a Genesis-technológia", "kind": "Főellenség",
             "description": "Khan megszerezte a Genesis-technológia egy példányát, és egy lakott bolygó közelében készül bevetni. A technológia hibás használata teljes ökológiai összeomlást okozhat.",
             "mission": "Állítsátok meg Khan tervét, és akadályozzátok meg a Genesis-technológia katasztrofális bevetését."},
            {"id": "species-8472", "name": "A 8472-es faj dimenziós áttörése", "kind": "Dimenziós fenyegetés",
             "description": "A 8472-es faj újabb átjárót nyitott a galaxisba. A térségben a hagyományos technológia megbízhatatlanná válik, és több lakott rendszer veszélybe kerül.",
             "mission": "Zárjátok le az átjárót, és akadályozzátok meg a fenyegetés továbbterjedését."},
        ],
    },
)


def normalize_date(value=None):
    if value is None:
        return datetime.now(TIMEZONE).date()
    if isinstance(value, datetime):
        return value.astimezone(TIMEZONE).date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def validate_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("A Team UP kihívás nem objektum.")
    universe = payload.get("universe") or {}
    threat = payload.get("threat") or {}
    characters = payload.get("characters")
    universe_id = str(universe.get("id") or "")
    if not universe_id or not universe.get("label") or not universe.get("continuity"):
        raise ValueError("A Team UP univerzum vagy folytonosság hiányzik.")
    known_universe = next((entry for entry in UNIVERSES if entry["id"] == universe_id), None)
    if known_universe is None:
        raise ValueError("A Team UP univerzum nem része az ellenőrzött induló katalógusnak.")
    for field in ("franchise", "label", "continuity"):
        if universe.get(field) != known_universe.get(field):
            raise ValueError("A Team UP univerzum-metaadata nem egyezik az ellenőrzött katalógussal.")
    if not isinstance(characters, list) or len(characters) != 15:
        raise ValueError("A Team UP pontosan 15 választható karaktert igényel.")
    names = [str(x.get("name") or "").strip().casefold() for x in characters]
    if any(not name for name in names) or len(set(names)) != 15:
        raise ValueError("A Team UP karakternevek hiányoznak vagy ismétlődnek.")
    tier_counts = {tier: 0 for tier in range(1, 6)}
    for character in characters:
        if character.get("universe_id") != universe_id:
            raise ValueError("A Team UP karakter másik univerzumból származik.")
        tier = character.get("tokens")
        if type(tier) is not int or tier not in tier_counts:
            raise ValueError("A Team UP karakter zsetonértéke csak 1 és 5 közötti egész lehet.")
        tier_counts[tier] += 1
    if any(count != 3 for count in tier_counts.values()):
        raise ValueError("A Team UP karakterpoolban minden zsetonszintből pontosan három kell.")
    expected_characters = {
        (character["name"].casefold(), character["tokens"])
        for character in known_universe["characters"]
    }
    actual_characters = {
        (character["name"].strip().casefold(), character["tokens"])
        for character in characters
    }
    if actual_characters != expected_characters:
        raise ValueError("A Team UP karakterlista nem egyezik az adott univerzum ellenőrzött szereplőivel.")
    if threat.get("universe_id") != universe_id or not threat.get("name") or not threat.get("description"):
        raise ValueError("A Team UP fenyegetés nem ugyanahhoz az univerzumhoz tartozik.")
    known_threat = next(
        (entry for entry in known_universe["threats"] if entry["id"] == threat.get("id")),
        None,
    )
    if known_threat is None or any(
        threat.get(field) != known_threat.get(field)
        for field in ("name", "kind", "description", "mission")
    ):
        raise ValueError("A Team UP fenyegetés nem egyezik az adott univerzum ellenőrzött fenyegetéseivel.")
    variant = payload.get("variant") or {}
    if variant not in CHALLENGE_VARIANTS:
        raise ValueError("A Team UP küldetésváltozata nem része az ellenőrzött katalógusnak.")
    if not str(payload.get("challenge_id") or "").strip():
        raise ValueError("A Team UP kihívásazonosítója hiányzik.")
    if not str(threat.get("mission") or "").strip():
        raise ValueError("A Team UP küldetésleírás hiányzik.")
    if payload.get("token_budget") != TOKEN_BUDGET or payload.get("team_size") != TEAM_SIZE:
        raise ValueError("A Team UP költségkerete vagy csapatlétszáma hibás.")
    if payload.get("no_solution") is not True:
        raise ValueError("A Team UP nyitott játékszabálya szerint a megoldás tiltott.")
    if payload.get("solution") or payload.get("winning_team") or payload.get("recommended_team"):
        raise ValueError("A Team UP nem tartalmazhat megoldást vagy ajánlott győztes csapatot.")
    return True


def choose_daily_challenge(edition_date):
    day = normalize_date(edition_date)
    manifest = edition_manifest(day)
    if manifest.get("three_day_section") != "team_up":
        raise ValueError("A megadott napon nem aktív a Team UP rovat.")
    cycle_number = (day - TEAM_UP_EPOCH).days // 3
    universe = deepcopy(UNIVERSES[cycle_number % len(UNIVERSES)])
    threat_index = (cycle_number // len(UNIVERSES)) % len(universe["threats"])
    variant_index = (cycle_number // (len(UNIVERSES) * len(universe["threats"]))) % len(CHALLENGE_VARIANTS)
    threat = deepcopy(universe["threats"][threat_index])
    variant = deepcopy(CHALLENGE_VARIANTS[variant_index])
    universe_id = universe["id"]
    characters = [
        {**character, "universe_id": universe_id}
        for character in universe["characters"]
    ]
    threat["universe_id"] = universe_id
    payload = {
        "universe": {
            "id": universe_id,
            "franchise": universe["franchise"],
            "label": universe["label"],
            "continuity": universe["continuity"],
        },
        "threat": threat,
        "variant": variant,
        "challenge_id": f"{cycle_number}:{universe_id}:{threat['id']}:{variant['id']}",
        "characters": characters,
        "token_budget": TOKEN_BUDGET,
        "team_size": TEAM_SIZE,
        "tier_descriptions": dict(TIER_DESCRIPTIONS),
        "no_solution": True,
    }
    validate_payload(payload)
    return payload


def build_record(edition_date, payload=None):
    day = normalize_date(edition_date).isoformat()
    if edition_manifest(day).get("three_day_section") != "team_up":
        raise ValueError("Team UP tartalom csak a háromnapos rotáció Team UP-napján készülhet.")
    payload = payload or choose_daily_challenge(day)
    validate_payload(payload)
    universe = payload["universe"]
    threat = payload["threat"]
    variant = payload["variant"]
    title = f"TEAM UP: {universe['label']} – {threat['name']} – {variant['label']}"
    summary = (
        f"Állíts össze öt karakterből álló csapatot {universe['label']} világából, "
        f"legfeljebb 10 zsetonért. A küldetés fókusza: {variant['label']}."
    )
    roster_lines = []
    for tier in range(5, 0, -1):
        names = [character["name"] for character in payload["characters"] if character["tokens"] == tier]
        roster_lines.append(f"{tier} ZSETON – " + ", ".join(names))
    roster_text = "\n".join(roster_lines)
    body = (
        f"UNIVERZUM\n{universe['label']} – {universe['continuity']}\n\n"
        f"A FENYEGETÉS\n{threat['description']}\n\n"
        f"A KÜLDETÉS\n{threat['mission']}\n\n"
        f"A KÜLDETÉS FÓKUSZA\n{variant['focus']}\n\n"
        f"A 15 BEVETHETŐ KARAKTER\n{roster_text}\n\n"
        "CSAPATÉPÍTÉS\n"
        "A 15 felkínált karakterből pontosan ötöt válassz. A teljes csapatkeret 10 zseton; "
        "minden karakter 1–5 zsetont ér. A karakterek és a fenyegetés ugyanahhoz az "
        "univerzumhoz tartoznak. Nincs előre megadott vagy ajánlott megoldás.\n\n"
        "A DÖNTÉS A TIÉD\n"
        "Milyen képességeket kombinálnál, kit bíznál meg az első feladattal, és hogyan "
        "osztanád el a csapat erőforrásait? A rovat nem árulja el, melyik összeállítás "
        "lenne sikeres."
    )
    return {
        "section_code": "team_up",
        "title": title,
        "summary": summary,
        "body": body,
        "source_name": "WORLD SHARDS – Team UP",
        "source_url": None,
        "image_url": None,
        "source_language": "hu",
        "status": "candidate",
        "relevance_score": 100,
        "metadata": {
            "content_type": "team_up",
            "preedited_record": True,
            "edition_date": day,
            "team_up": payload,
        },
    }


def main():
    edition_date = normalize_date(os.getenv("EDITION_DATE")).isoformat()
    manifest = edition_manifest(edition_date)
    if manifest.get("three_day_section") != "team_up":
        LOGGER.info("A Team UP ma nem aktív; a háromnapos rotáció szerint kihagyva.")
        return
    client = create_resilient_client(
        os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY")
    )
    existing = (
        client.table("shard_content_items")
        .select("id")
        .eq("section_code", "team_up")
        .contains("metadata", {"edition_date": edition_date, "content_type": "team_up"})
        .limit(1)
        .execute()
    )
    if existing.data:
        LOGGER.info("A mai Team UP már elkészült.")
        return
    record = build_record(edition_date)
    saved = client.table("shard_content_items").insert(record).execute()
    if not saved.data:
        raise RuntimeError("A Team UP tartalmát nem sikerült elmenteni.")
    LOGGER.info(
        "Team UP kész: %s / %s karakter / 10 zsetonkeret.",
        record["metadata"]["team_up"]["universe"]["label"],
        len(record["metadata"]["team_up"]["characters"]),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    main()
