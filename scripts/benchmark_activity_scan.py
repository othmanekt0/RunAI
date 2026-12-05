"""Benchmark both local image readers against manually transcribed fields."""
import argparse
from dataclasses import asdict
from datetime import date
from io import BytesIO
import json
from pathlib import Path
from statistics import median
from subprocess import SubprocessError
from time import perf_counter

from PIL import Image, ImageEnhance, ImageFilter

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


def stressed_image(path, variant):
    with Image.open(path) as source:
        image = source.convert("RGB")
    quality = 88
    if variant == "small":
        image.thumbnail((400, 650))
    elif variant == "compressed":
        quality = 20
    elif variant == "low_contrast":
        image = ImageEnhance.Contrast(image).enhance(0.45)
    elif variant == "blurred":
        image = image.filter(ImageFilter.GaussianBlur(1.5))
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def duration_fallback(ocr, vision, truth):
    if "read" not in ocr:
        return ocr
    if ocr["read"]["duration_seconds"] is not None:
        return ocr
    result = ocr["read"] | {"duration_seconds": vision.get("read", {}).get("duration_seconds")}
    return {"seconds": round(ocr["seconds"] + vision["seconds"], 2), "read": result,
            "matches": {key: value == truth[key] for key, value in result.items()}}


def summarize(cases, engine):
    evaluated = [case[engine] for case in cases if engine in case]
    if not evaluated:
        return None
    fields = ("day", "distance", "duration_seconds", "tagged")
    return {"cases": len(evaluated),
            "correct_by_field": {key: sum(result["matches"].get(key, False) for result in evaluated)
                                 for key in fields},
            "errors": sum("error" in result for result in evaluated),
            "median_seconds": round(median(result["seconds"] for result in evaluated), 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path, help="Directory containing the six numbered synthetic captures.")
    parser.add_argument("real_tagged", type=Path, help="Original activity showing 8.44 km.")
    parser.add_argument("real_normal", type=Path, help="Original activity showing 5.01 km.")
    parser.add_argument("--model", default=DEFAULT_VISION_MODEL)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ocr-only", action="store_true")
    parser.add_argument("--stress", action="store_true", help="Add two degraded variants per fictional image.")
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
    inputs = [(name, path.read_bytes(), expected, "original") for name, path, expected in cases]
    if args.stress:
        for index, (name, path, expected) in enumerate(cases[2:]):
            variants = (("small", "compressed"), ("low_contrast", "blurred"))[index % 2]
            inputs.extend((f"{name}_{variant}", stressed_image(path, variant), expected, variant)
                          for variant in variants)
    for name, image, expected, variant in inputs:
        truth = asdict(expected)
        case = {"case": name, "variant": variant, "expected": truth, "ocr": score(scan_capture, image, truth)}
        if not args.ocr_only:
            case["vision"] = score(lambda data: scan_with_vision(data, model=args.model), image, truth)
            case["hybrid"] = duration_fallback(case["ocr"], case["vision"], truth)
        results.append(case)
        summaries = {label: {engine: summarize(group, engine) for engine in ("ocr", "vision", "hybrid")}
                     for label, group in (("all", results),
                         ("original", [item for item in results if item["variant"] == "original"]),
                         ("stress", [item for item in results if item["variant"] != "original"]))}
        args.output.write_text(json.dumps({"vision_model": args.model, "summary": summaries, "cases": results},
                                         indent=2, default=str),
                               encoding="utf-8")
        print(json.dumps(results[-1], default=str), flush=True)


if __name__ == "__main__":
    main()
