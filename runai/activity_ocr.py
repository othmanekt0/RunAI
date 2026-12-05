"""Extract editable activity fields from a local screenshot."""
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unicodedata

from PIL import Image, ImageOps


MONTHS = (
    ("january", "janvier"), ("february", "fevrier"), ("march", "mars"),
    ("april", "avril"), ("may", "mai"), ("june", "juin"), ("july", "juillet"),
    ("august", "aout"), ("september", "septembre"), ("october", "octobre"),
    ("november", "novembre"), ("december", "decembre"),
)


@dataclass(frozen=True)
class ActivityScan:
    day: date | None
    distance: float | None
    duration_seconds: int | None
    tagged: bool


def parse_capture_text(text):
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    months = {name: index for index, names in enumerate(MONTHS, 1) for name in names}
    names = "|".join(months)
    day = None
    if match := re.search(rf"\b({names})\s+(\d{{1,2}}),?\s+(\d{{4}})\b", plain):
        month_name, number, year = match.groups()
    elif match := re.search(rf"\b(\d{{1,2}})\s+({names})\s+(\d{{4}})\b", plain):
        number, month_name, year = match.groups()
    if match:
        try:
            day = date(int(year), months[month_name], int(number))
        except ValueError:
            pass
    distance = None
    if found := re.search(r"\bdistance\s*[:\n ]*([0-9]+(?:[.,][0-9]+)?)\s*km\b", plain):
        value = float(found[1].replace(",", "."))
        if 0.01 <= value <= 300:
            distance = value
    seconds = None
    # Windows OCR can read the colon in a time as a dot or a bullet.
    separator = r"[ 	]*[:.•·∙]{1,3}[ 	]*"
    time_label = r"\b(?:moving time|temps (?:de deplacement|en mouvement))\s*[:\n ]*"
    if found := re.search(time_label + rf"(\d{{1,3}}(?:{separator}\d{{2}}){{1,2}})(?![\d:.•·∙])", plain):
        parts = [int(part) for part in re.split(separator, found[1])]
    elif found := re.search(time_label + r"(?:(\d{1,2})\s*h\s*)?(\d{1,3})\s*min"
                            r"(?:[ \t]*(\d{1,2})\s*s\b)?", plain):
        hours, minutes, remainder = (int(value or 0) for value in found.groups())
        parts = [hours, minutes, remainder] if found[1] else [minutes, remainder]
    else:
        parts = []
    total = sum(part * 60 ** index for index, part in enumerate(reversed(parts)))
    if all(part < 60 for part in parts[1:]) and 0 < total <= 86400:
        seconds = total
    return ActivityScan(day, distance, seconds, bool(re.search(
        r"\b(?:tagged in this activity|identifie(?:e)? dans cette activite)\b", plain)))


def scan_capture(image_bytes):
    if len(image_bytes) > 10 * 1024 * 1024:
        raise ValueError("Choisis une capture de 10 Mo maximum.")
    with Image.open(BytesIO(image_bytes)) as decoded, TemporaryDirectory() as directory:
        image = ImageOps.exif_transpose(decoded).convert("RGB")
        image.thumbnail((2000, 2000))
        path = Path(directory) / "capture.jpg"
        image.save(path, quality=94)
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
             str(Path(__file__).with_suffix(".ps1")), "-ImagePath", str(path)],
            capture_output=True, check=True, timeout=20, encoding="utf-8", errors="replace",
        )
    return parse_capture_text(result.stdout)
