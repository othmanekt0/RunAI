"""Benchmark both local image readers against manually transcribed fields."""
import argparse
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
from subprocess import SubprocessError
from time import perf_counter

from PIL import Image

from runai.activity_ocr import ActivityScan, scan_capture
from runai.activity_vision import DEFAULT_VISION_MODEL, scan_with_vision


def score(reader, image, truth):
    start = perf_counter()
    try:
        values = asdict(reader(image))
    except (OSError, ValueError, TypeError, KeyError, SubprocessError, Image.DecompressionBombError) as error:
        return {"seconds": round(perf_counter() - start, 2), "error": type(error).__name__, "matches": {}}
    return {"seconds": round(perf_counter() - start, 2), "read": values,
            "matches": {key: value == truth[key] for key, value in values.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path, help="Directory containing the six numbered synthetic captures.")
    parser.add_argument("real_tagged", type=Path, help="Original activity showing 8.44 km.")
    parser.add_argument("real_normal", type=Path, help="Original activity showing 5.01 km.")
    parser.add_argument("--model", default=DEFAULT_VISION_MODEL)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ocr-only", action="store_true")
    args = parser.parse_args()
    cases = [
        ("real_tagged", args.real_tagged, ActivityScan(date(2026, 12, 3), 8.44, 3358, True)),
        ("real_normal", args.real_normal, ActivityScan(date(2026, 11, 30), 5.01, 1632, False)),
    ]
    for index, distance, duration, tagged in [
        (1, 8.44, 3358, False), (2, 7.20, 2535, False), (3, 11.0, 3972, False),
        (4, 6.25, 2321, True), (5, 5.50, None, False), (6, 11.0, 3972, False),
    ]:
        path, = args.fixtures.glob(f"{index:02d}-*.png")
        cases.append((f"fixture_{index:02d}", path, ActivityScan(date.fromisoformat(path.name[3:13]),
                                                                 distance, duration, tagged)))
    results = []
    for name, path, expected in cases:
        image = path.read_bytes()
        truth = asdict(expected)
        case = {"case": name, "expected": truth, "ocr": score(scan_capture, image, truth)}
        if not args.ocr_only:
            case["vision"] = score(lambda data: scan_with_vision(data, model=args.model), image, truth)
        results.append(case)
        args.output.write_text(json.dumps({"vision_model": args.model, "cases": results}, indent=2, default=str),
                               encoding="utf-8")
        print(json.dumps(results[-1], default=str), flush=True)


if __name__ == "__main__":
    main()
