"""Search vetted PDF tables/figures using their captions and CLIP image embeddings."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pymupdf

from runai.document_search import MODEL, REVIEWED_FILES, ROOT, reviewed_sources

TEXT_CLIP = "Qdrant/clip-ViT-B-32-text"
IMAGE_CLIP = "Qdrant/clip-ViT-B-32-vision"

# Curated page anchors are tied to the hashes in the reviewed source register.
FIGURES = [
    ("nhs-couch-to-5k", 1, "Couch to 5K running and walking timetable for early weeks"),
    ("nhs-couch-to-5k", 2, "Couch to 5K running schedule for the later weeks and final runs"),
    ("plos-affutage", 7, "Study selection flow chart and before versus after tapering time trial forest plot"),
    ("plos-affutage", 8, "Time trial forest plots comparing control and experimental athletes and comparing overload training with conventional tapering"),
    ("plos-affutage", 10, "Forest plots of maximal oxygen uptake and economy of movement before and after tapering"),
    ("plos-semi", 6, "Foot strike pattern distribution across half-marathon performance groups"),
    ("plos-marathon", 12, "Proportion of marathon runners hitting the wall by slowdown threshold, sex, age and ability"),
]


@dataclass(frozen=True)
class Figure:
    id: str
    document: str
    page: int
    title: str
    caption: str
    url: str
    image: bytes


def reviewed_figures():
    sources = {source["id"]: source for source in json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))}
    hashes = REVIEWED_FILES | {source["id"]: source["reviewed"]["sha256"] for source in reviewed_sources()}
    verified = {}
    for identifier, page, caption in FIGURES:
        source = sources[identifier]
        if identifier not in verified:
            path = ROOT / "raw" / source["filename"]
            payload = path.read_bytes()
            if sha256(payload).hexdigest() != hashes[identifier]:
                raise ValueError(f"Version du PDF à vérifier : {identifier}")
            verified[identifier] = payload
        with pymupdf.open(stream=verified[identifier], filetype="pdf") as document:
            image = document[page - 1].get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2)).tobytes("png")
        yield Figure(f"{identifier}:{page}", identifier, page, source["title"], caption,
                     f"{source['download_url'].split('#', 1)[0]}#page={page}", image)


def normalized(vectors):
    array = np.asarray(list(vectors), dtype=np.float32)
    return array / np.maximum(np.linalg.norm(array, axis=-1, keepdims=True), 1e-10)


def standard(values):
    return (values - values.mean()) / max(float(values.std()), 1e-6)


class FigureSearch:
    def __init__(self, *, download=False):
        from fastembed import ImageEmbedding, TextEmbedding

        self.figures = list(reviewed_figures())
        kwargs = {"cache_dir": str(ROOT / "model-cache"), "local_files_only": not download, "threads": 2}
        self.text = TextEmbedding(MODEL, **kwargs)
        self.clip = TextEmbedding(TEXT_CLIP, **kwargs)
        image_encoder = ImageEmbedding(IMAGE_CLIP, **kwargs)
        self.captions = normalized(self.text.embed([figure.caption for figure in self.figures]))
        with TemporaryDirectory() as directory:
            paths = []
            for index, figure in enumerate(self.figures):
                path = Path(directory) / f"{index}.png"
                path.write_bytes(figure.image)
                paths.append(path)
            self.images = normalized(image_encoder.embed(paths))

    def scores(self, question):
        captions = self.captions @ normalized(self.text.embed([question]))[0]
        images = self.images @ normalized(self.clip.embed([question]))[0]
        return captions, images

    def search(self, question, limit=3):
        caption, image = self.scores(question)
        score = 0.75 * standard(caption) + 0.25 * standard(image)
        return [self.figures[index] for index in np.argsort(-score)[:limit]]


@lru_cache(maxsize=1)
def visual_index():
    return FigureSearch()
