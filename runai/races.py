"""Public AIMS calendar adapter, with a dated offline snapshot."""

import json
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup
from icalendar import Calendar

CALENDAR_URL = "https://aims-worldrunning.org/calendar.html"
FEED_URL = "https://aims-worldrunning.org/events.ics"
SNAPSHOT_PATH = Path(__file__).with_name("races_snapshot.json")
LOCAL_CATALOG_PATH = Path(__file__).with_name("races_maroc_france.json")
SUPPORTED_CITIES = {
    "Maroc": (
        "Agadir", "Al Hoceïma", "Béni Mellal", "Berkane", "Casablanca", "Chefchaouen",
        "Dakhla", "El Jadida", "Errachidia", "Essaouira", "Fès", "Ifrane", "Kénitra",
        "Khouribga", "Laâyoune", "Marrakech", "Meknès", "Mohammédia", "Nador",
        "Ouarzazate", "Oujda", "Rabat", "Safi", "Salé", "Settat", "Tanger",
        "Taroudant", "Taza", "Témara", "Tétouan",
    ),
    "France": (
        "Aix-en-Provence", "Ajaccio", "Amiens", "Angers", "Annecy", "Bayonne",
        "Besançon", "Bordeaux", "Brest", "Caen", "Cannes", "Clermont-Ferrand",
        "Dijon", "Grenoble", "La Rochelle", "Le Havre", "Le Mans", "Lille",
        "Limoges", "Lyon", "Marseille", "Metz", "Montpellier", "Nancy", "Nantes",
        "Nice", "Nîmes", "Orléans", "Paris", "Perpignan", "Poitiers", "Reims",
        "Rennes", "Rouen", "Saint-Étienne", "Strasbourg", "Toulon", "Toulouse", "Tours",
    ),
}
# Explicit race venues, never the organiser's postal address from the ICS feed.
AIMS_CITIES = {
    "642": ("Marrakech",), "835": ("Marrakech",), "10449": ("Fès",),
    "901": ("La Rochelle",), "878": ("Nice", "Cannes"),
}
COUNTRIES = {
    "MAR": "Maroc", "FRA": "France", "GER": "Allemagne", "GBR": "Royaume-Uni",
    "USA": "États-Unis", "ESP": "Espagne", "ITA": "Italie", "POR": "Portugal",
    "NED": "Pays-Bas", "BEL": "Belgique", "SUI": "Suisse", "AUT": "Autriche",
    "JPN": "Japon", "CHN": "Chine", "AUS": "Australie", "NZL": "Nouvelle-Zélande",
    "CAN": "Canada", "GRE": "Grèce", "TUR": "Turquie", "IRL": "Irlande",
    "RSA": "Afrique du Sud", "KEN": "Kenya", "ETH": "Éthiopie", "EGY": "Égypte",
    "TUN": "Tunisie", "ALG": "Algérie", "UAE": "Émirats arabes unis",
    "ANG": "Angola", "ARG": "Argentine", "ARM": "Arménie", "ARU": "Aruba",
    "ATA": "Antarctique", "BAN": "Bangladesh", "BAR": "Barbade", "BHU": "Bhoutan",
    "BOT": "Botswana", "BRA": "Brésil", "BRU": "Brunei", "BUL": "Bulgarie",
    "CAM": "Cambodge", "CAY": "Îles Caïmans", "CHI": "Chili", "COL": "Colombie",
    "CRC": "Costa Rica", "CRO": "Croatie", "CUB": "Cuba", "CUR": "Curaçao",
    "CYP": "Chypre", "CZE": "Tchéquie", "DEN": "Danemark", "DOM": "République dominicaine",
    "ECU": "Équateur", "EST": "Estonie", "FIN": "Finlande", "FLK": "Îles Malouines",
    "FRO": "Îles Féroé", "GEO": "Géorgie", "GRN": "Grenade", "HKG": "Hong Kong",
    "HUN": "Hongrie", "INA": "Indonésie", "IND": "Inde", "ISL": "Islande",
    "ISR": "Israël", "JAM": "Jamaïque", "JOR": "Jordanie", "KAZ": "Kazakhstan",
    "KGZ": "Kirghizistan", "KOR": "Corée du Sud", "KSA": "Arabie saoudite",
    "KUW": "Koweït", "LAO": "Laos", "LBR": "Liberia", "LIB": "Liban",
    "LTU": "Lituanie", "LUX": "Luxembourg", "MAC": "Macao", "MAD": "Madagascar",
    "MAS": "Malaisie", "MDA": "Moldavie", "MDV": "Maldives", "MEX": "Mexique",
    "MKD": "Macédoine du Nord", "MLT": "Malte", "MNP": "Îles Mariannes du Nord",
    "NEP": "Népal", "NOR": "Norvège", "NPO": "Pôle Nord", "OMA": "Oman",
    "PAN": "Panama", "PAR": "Paraguay", "PER": "Pérou", "PHI": "Philippines",
    "POL": "Pologne", "PUR": "Porto Rico", "QAT": "Qatar", "ROU": "Roumanie",
    "RUS": "Russie", "RWA": "Rwanda", "SIN": "Singapour", "SLO": "Slovénie",
    "SRB": "Serbie", "SRI": "Sri Lanka", "SVK": "Slovaquie", "SWE": "Suède",
    "TAN": "Tanzanie", "THA": "Thaïlande", "TJK": "Tadjikistan", "TPE": "Taïwan",
    "TRI": "Trinité-et-Tobago", "UKR": "Ukraine", "URU": "Uruguay",
    "UZB": "Ouzbékistan", "VEN": "Venezuela", "VIE": "Vietnam", "ZIM": "Zimbabwe",
}
def normalize(text: str) -> str:
    return "".join(
        character for character in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(character)
    ).strip()


@dataclass(frozen=True)
class Race:
    id: str
    name: str
    country: str
    start_date: date
    end_date: date
    distances: tuple[str, ...]
    source_url: str
    organizer_url: str | None
    cities: tuple[str, ...] = ()
    verified_at: str | None = None

    def to_dict(self):
        result = asdict(self)
        result["start_date"] = self.start_date.isoformat()
        result["end_date"] = self.end_date.isoformat()
        return result

    @classmethod
    def from_dict(cls, value):
        return cls(
            **(value | {
                "start_date": date.fromisoformat(value["start_date"]),
                "end_date": date.fromisoformat(value["end_date"]),
                "distances": tuple(value["distances"]),
                "cities": tuple(value.get("cities", ())),
            })
        )


def parse_calendar(ics: bytes, html: bytes) -> list[Race]:
    soup = BeautifulSoup(html.decode("utf-8", errors="replace"), "html.parser")
    entries_by_id = {}
    entries_by_name = {}
    for item in soup.select(".calendar-item"):
        if not item.select_one(".calendar-date-ok"):
            continue
        links = item.select('.calendar-race-name a[href*="/races/"]')
        country = item.select_one("a.calendar-country-code")
        info = item.select_one(".calendar-supinfo")
        if not links or country is None or info is None:
            continue
        code = country.get_text(strip=True)
        categories = set(re.findall(r"\b[MHRCU]\b", info.get_text(" ", strip=True)))
        distances = []
        if "M" in categories:
            distances.append("marathon")
        if "H" in categories:
            distances.append("half")
        # R means an unspecified road race. Only explicit 5K/10K names add those distances.
        name = links[0].get_text(" ", strip=True)
        for distance, pattern in (("5k", r"(?<![\d.])5\s*k(?:m)?\b"), ("10k", r"(?<![\d.])10\s*k(?:m)?\b")):
            if re.search(pattern, name, re.IGNORECASE):
                distances.append(distance)
        entry = (code, tuple(distances), links[0]["href"])
        event_link = item.select_one('.calendar-date a[href*="/events/"]')
        if event_link:
            event_id = event_link["href"].rsplit("/", 1)[-1].removesuffix(".ics")
            entries_by_id[event_id] = entry
        for link in links:
            entries_by_name[normalize(link.get_text(" ", strip=True))] = entry

    races = {}
    for event in Calendar.from_ical(ics).walk("VEVENT"):
        name = str(event.get("SUMMARY", "")).strip()
        if str(event.get("STATUS", "")).upper() == "CANCELLED":
            continue
        uid = str(event.get("UID", ""))
        entry = entries_by_id.get(uid.rsplit("-", 1)[-1]) or entries_by_name.get(normalize(name))
        if not entry or not entry[1] or "DTSTART" not in event:
            continue
        start = event.decoded("DTSTART")
        end = event.decoded("DTEND") if "DTEND" in event else start + timedelta(days=1)
        if isinstance(start, datetime):
            start = start.date()
        if isinstance(end, datetime):
            end = end.date()
        # AIMS uses exclusive all-day DTEND values.
        end = max(start, end - timedelta(days=1))
        code, distances, source_url = entry
        country = COUNTRIES.get(code, code)
        organizer = str(event.get("URL", "")).strip()
        if organizer.startswith("www."):
            organizer = "https://" + organizer
        if not organizer.startswith(("https://", "http://")):
            organizer = None
        races[uid] = Race(uid, name, country, start, end, distances, source_url, organizer)
    if not races:
        raise ValueError("Le calendrier ne contient aucune course exploitable.")
    return sorted(races.values(), key=lambda race: (race.start_date, race.name))


def search_races(races, *, today, distance=None, country="", city=""):
    query = normalize(city)
    return [
        race for race in races
        if race.end_date >= today
        and (distance is None or distance in race.distances)
        and (not country or race.country == country)
        and (not query or any(query == normalize(venue) for venue in race.cities))
    ]


def cities_for_country(country, races=()):
    if country not in SUPPORTED_CITIES:
        return []
    return sorted(
        set(SUPPORTED_CITIES[country]) | {
            city for race in races if race.country == country for city in race.cities
        }, key=normalize,
    )


def regional_catalog(catalog):
    """Scope the live feed and supplement it with dated organiser-verified entries."""
    races = []
    for value in catalog["races"]:
        race = Race.from_dict(value)
        if race.country not in SUPPORTED_CITIES:
            continue
        race_number = race.source_url.rsplit("/", 1)[-1].removesuffix(".html")
        cities = AIMS_CITIES.get(race_number, race.cities)
        # An unmapped new event remains available at country level until its venue is verified.
        races.append(replace(race, cities=cities, verified_at=catalog["loaded_at"][:10]))
    local = json.loads(LOCAL_CATALOG_PATH.read_text(encoding="utf-8"))
    races.extend(Race.from_dict(value | {"verified_at": local["verified_at"]}) for value in local["races"])
    return catalog | {
        "races": [race.to_dict() for race in sorted(races, key=lambda race: (race.start_date, race.name))],
        "countries": list(SUPPORTED_CITIES),
        "local_verified_at": local["verified_at"],
    }


def download(url):
    request = Request(url, headers={"User-Agent": "RunAI/0.1 (public race calendar)"})
    with urlopen(request, timeout=8) as response:
        content = response.read(3_000_001)
    if len(content) > 3_000_000:
        raise ValueError("Le calendrier dépasse la taille attendue.")
    return content


@lru_cache(maxsize=1)
def _load_catalog(hour):
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            ics, html = list(executor.map(download, (FEED_URL, CALENDAR_URL)))
        races = parse_calendar(ics, html)
        return {
            "races": [race.to_dict() for race in races],
            "loaded_at": datetime.now(timezone.utc).isoformat(),
            "mode": "live",
            "source_url": CALENDAR_URL,
        }
    except (OSError, URLError, ValueError, KeyError, TypeError):
        snapshot = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        return snapshot | {"mode": "snapshot"}


def load_catalog():
    return regional_catalog(_load_catalog(int(time.time() // 3600)))
