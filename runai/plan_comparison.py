"""Compare published weekly volumes without generating training advice."""
import re
import unicodedata

DEMO_QUESTION = "Comment le volume évolue-t-il entre les semaines 3 et 4 du plan semi-marathon ?"


def compare_plan_weeks(question, catalog):
    plain = unicodedata.normalize("NFKD", question.lower()).encode("ascii", "ignore").decode()
    pair = re.search(r"\bsemaines?\s+(\d+)\s*(?:et|a|puis|vs\.?|,|-)\s*(?:semaine\s+)?(\d+)\b", plain)
    if not pair or not re.search(r"\b(?:volume|kilometrage|mileage)\b", plain):
        return None
    distances = re.findall(r"\b(?:semi[- ]?marathon|marathon|10\s*k(?:m)?)\b", plain)
    aliases = {"semimarathon": "Semi-marathon", "marathon": "Marathon", "10km": "10 km", "10k": "10 km"}
    choices = {aliases[re.sub(r"[- ]", "", distance)] for distance in distances}
    if len(choices) != 1:
        return "Précise une seule distance : 10 km, semi-marathon ou marathon.", []
    plan = next(item for item in catalog["plans"] if item["distance"] in choices)
    numbers = [int(number) for number in pair.groups()]
    weeks = {item["week"]: item for item in plan["weeks"]}
    if any(number not in weeks for number in numbers):
        return f"Le plan {plan['distance']} comporte {len(weeks)} semaines. Choisis deux semaines de ce plan.", []
    before, after = [weeks[number] for number in numbers]

    def km(miles):
        return f"{miles * 1.609344:.1f}".replace(".", ",")

    sources = [
        {"week": item["week"], "url": f"{plan['url']}#L{item['line']}",
         "volume": f"{item['miles']} miles (≈ {km(item['miles'])} km)"}
        for item in (before, after)
    ]
    body = (f"Dans le plan {plan['distance']} de {catalog['author']}, le volume annoncé est de "
            f"{sources[0]['volume']} en semaine {numbers[0]} et de {sources[1]['volume']} en semaine {numbers[1]}.")
    delta = after["miles"] - before["miles"]
    if before["race_extra"] or after["race_extra"]:
        race_weeks = " et ".join(str(item["week"]) for item in (before, after) if item["race_extra"])
        body += f" La distance de la course est à ajouter au volume indiqué en semaine {race_weeks}."
    if delta:
        direction = "baisse" if delta < 0 else "hausse"
        body += f" Cela représente une {direction} de {abs(delta)} miles (≈ {km(abs(delta))} km) sur les volumes annoncés."
    else:
        body += " Les deux volumes annoncés sont identiques."
    return body, sources
