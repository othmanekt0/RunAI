"""Cell extraction for the reviewed two-page edition of NHS Couch to 5K."""
import re

import pymupdf

PDF_SHA256 = "c7dffd6cf49949eb1874b6989a33c66c9ce73dcd0dd1948512b33a2886da7957"
COLUMNS = (90, 224, 358, 493, 628, 774)
ROWS = ((124, 259, 345, 410), (126, 248, 342, 366))
LABELS = re.compile(r"(Warm-up|Final run|Cool-down|Run|Walk|Repeat):")
VALUES = re.compile(r"(?:\d+ mins?(?: \d+ secs?)?(?: walk)?|\d+ times)")


def extract_sessions(page, digest):
    if digest != PDF_SHA256:
        return []
    page_index = page.number
    rows = ROWS[page_index]
    sessions = []
    for column in range(5 - page_index):
        week = 1 + column + 5 * page_index
        for row in range(3):
            bounds = [COLUMNS[column], rows[row], COLUMNS[column + 1], rows[row + 1]]
            # Page 2 has a promotional message under the last repeat cell.
            if page_index == 1 and row == 2 and week != 9:
                bounds[3] = 405
            cell = " ".join(page.get_text(clip=pymupdf.Rect(bounds)).split())
            repeat = re.fullmatch(r"Repeat week (\d+) Run (\d+)", cell)
            steps = []
            if repeat:
                reference = {"week": int(repeat[1]), "session": int(repeat[2])}
                if reference != {"week": week, "session": 1} or row == 0:
                    raise ValueError(f"Unexpected repeat in week {week}, session {row + 1}")
            else:
                reference = None
                labels = LABELS.findall(cell)
                value_text = LABELS.sub("", cell).strip()
                values = VALUES.findall(value_text)
                if not labels or len(labels) != len(values) or " ".join(values) != value_text:
                    raise ValueError(f"Could not pair steps in week {week}, session {row + 1}")
                steps = [{"action": label, "value": value} for label, value in zip(labels, values, strict=True)]
            sessions.append({"week": week, "session": row + 1, "page": page_index + 1,
                             "bounds": bounds, "steps": steps, "repeat": reference})
    return sessions
