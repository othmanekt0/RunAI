"""Local PDF ingestion. No model calls, downloads or vector writes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pymupdf

from runai.nhs_table import extract_sessions

ROOT = Path(__file__).resolve().parents[1]


def passages(text: str, size: int = 180, overlap: int = 30) -> list[str]:
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("Invalid passage size/overlap")
    words = text.split()
    result = []
    for start in range(0, len(words), size - overlap):
        result.append(" ".join(words[start:start + size]))
        if start + size >= len(words):
            break
    return result


def extract(source: dict, raw_dir: Path) -> dict:
    if source.get("rights_status") != "documented":
        raise ValueError("Document rights must be documented before ingestion")
    pdf_path = (raw_dir / source["filename"]).resolve()
    if not pdf_path.is_relative_to(raw_dir.resolve()):
        raise ValueError("PDF must remain inside the corpus directory")
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    pages = []
    with pymupdf.open(pdf_path) as pdf:
        if pdf.needs_pass:
            raise ValueError("Password-protected PDF")
        for number, page in enumerate(pdf, start=1):
            text = page.get_text("text", sort=True).strip()
            status = "needs_ocr" if len(text.split()) < 10 else "needs_review"
            sessions = extract_sessions(page, digest) if source["id"] == "nhs-couch-to-5k" else []
            pages.append({"page": number, "text": text, "status": status, "sessions": sessions,
                          "passages": [
                              {"id": f"{source['id']}:{digest}:p{number}:{index}",
                               "page": number, "text": chunk}
                              for index, chunk in enumerate(passages(text), start=1)
                          ] if status != "needs_ocr" else []})
    return {"schema_version": 1, "extractor": "pymupdf-text-sort-v1",
            "source": source, "sha256": digest, "pages": pages,
            "index_ready": False}


def ingest(manifest: Path, raw_dir: Path, output_dir: Path) -> list[dict]:
    sources = json.loads(manifest.read_text(encoding="utf-8"))
    results = []
    for source in sources:
        if source.get("rights_status") != "documented":
            continue
        results.append(extract(source, raw_dir))
    output_dir.mkdir(parents=True, exist_ok=True)
    for result in results:
        # IDs are validated before they can become output filenames.
        source_id = result["source"]["id"]
        if not source_id or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in source_id):
            raise ValueError("Invalid source ID")
        path = output_dir / f"{source_id}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract registered PDFs for human review")
    parser.add_argument("--manifest", type=Path, default=ROOT / "corpus/sources.json")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "corpus/raw")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "corpus/processed")
    args = parser.parse_args()
    for item in ingest(args.manifest, args.raw_dir, args.output_dir):
        print(f"{item['source']['id']}: {len(item['pages'])} pages; review required")
