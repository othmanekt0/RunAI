"""Restore versioned corpus assets on a fresh installation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import Request, urlopen

from runai.document_search import MODEL, REVIEWED_FILES, ROOT
from runai.documents import ingest


def prepare(source_dir=None):
    manifest = ROOT / "sources.json"
    raw = ROOT / "raw"
    raw.mkdir(exist_ok=True)
    sources = json.loads(manifest.read_text(encoding="utf-8"))
    for source in sources:
        if source.get("rights_status") != "documented":
            continue
        filename = source["filename"]
        if Path(filename).name != filename or not filename.endswith(".pdf"):
            raise ValueError("Nom de PDF invalide.")
        target = raw / filename
        if target.exists():
            payload = target.read_bytes()
        elif source_dir is not None:
            payload = (source_dir / filename).read_bytes()
        else:
            request = Request(source["download_url"], headers={"User-Agent": "RunAI/1.0 corpus setup"})
            with urlopen(request, timeout=45) as response:
                payload = response.read(50 * 1024 * 1024 + 1)
        expected = REVIEWED_FILES.get(source["id"]) or source.get("reviewed", {}).get("sha256")
        if not payload.startswith(b"%PDF-") or len(payload) > 50 * 1024 * 1024:
            raise ValueError(f"PDF invalide ou trop volumineux : {filename}")
        if expected and sha256(payload).hexdigest() != expected:
            raise ValueError(f"Version du PDF à vérifier : {filename}")
        if not target.exists():
            target.write_bytes(payload)
    return ingest(manifest, raw, ROOT / "processed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="Reuse legally obtained PDF originals from a local directory.")
    parser.add_argument("--prepare-encoder", action="store_true")
    args = parser.parse_args()
    for document in prepare(args.source_dir):
        print(f"{document['source']['id']}: {len(document['pages'])} pages")
    if args.prepare_encoder:
        from fastembed import TextEmbedding
        TextEmbedding(MODEL, cache_dir=str(ROOT / "model-cache"))
