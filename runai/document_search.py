"""Search the reviewed pilot corpus in a local Qdrant collection."""
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path
from urllib.request import Request, urlopen

from qdrant_client import QdrantClient, models

ROOT = Path(__file__).resolve().parents[1] / "corpus"
COLLECTION = "reviewed_passages"
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MIN_SIMILARITY = 0.52
REVIEWED_FILES = {
    "nhs-couch-to-5k": "c7dffd6cf49949eb1874b6989a33c66c9ce73dcd0dd1948512b33a2886da7957",
    "plos-affutage": "b61e164c219a9efb138aafc1c1e7f840066449148dff699f3c90a04b870c3092",
}
STOP_WORDS = set("a au aux avec ce cet cette dans de des du en est et il la le les me ne par plus pour que quel quelle quels qui se semaine seance sur un une what the of and how is in".split())


def terms(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]+", text)) - STOP_WORDS


def reviewed_sources():
    entries = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    return [entry for entry in entries if entry.get("rights_status") == "documented" and "reviewed" in entry]


def reviewed_passages():
    records = {}
    studies = reviewed_sources()
    versions = REVIEWED_FILES | {entry["id"]: entry["reviewed"]["sha256"] for entry in studies}
    for name, digest in versions.items():
        record = json.loads((ROOT / "processed" / f"{name}.json").read_text(encoding="utf-8"))
        original = ROOT / "raw" / record["source"]["filename"]
        if record["sha256"] != digest or hashlib.sha256(original.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Version à vérifier de nouveau : {name}")
        records[name] = record
    nhs = records["nhs-couch-to-5k"]
    yield {
        "id": "nhs-overview", "title": nhs["source"]["title"],
        "url": nhs["source"]["download_url"], "page": 1,
        "text": "Le programme NHS Couch to 5K est un programme de 9 semaines pour débuter la course à pied.",
        "keywords": "nhs couch 5k duree nombre semaines debutant programme",
        "audience": "Débutants préparant un 5 km",
    }
    for page in nhs["pages"]:
        for session in page["sessions"]:
            week, run = session["week"], session["session"]
            reference = session["repeat"]
            if reference:
                body = f"Répéter la séance {reference['session']} de la semaine {reference['week']}."
            else:
                body = " · ".join(f"{step['action']} : {step['value']}" for step in session["steps"])
            yield {
                "id": f"nhs-{week}-{run}", "title": nhs["source"]["title"],
                "url": nhs["source"]["download_url"], "page": session["page"],
                "text": f"Semaine {week}, séance {run}. {body}", "week": week, "session": run,
                "keywords": "nhs programme couch 5k course marche repetitions",
            }
    plos = records["plos-affutage"]
    # French summary checked against the results text on page 8. Figure
    # captions, sidebar metadata and flat table text are excluded.
    yield {
        "id": "plos-resultats", "title": plos["source"]["title"],
        "url": plos["source"]["download_url"], "page": 8,
        "text": "Résumé de RunAI : dans cette méta-analyse d’athlètes d’endurance, une stratégie d’affûtage de 21 jours, avec un volume réduit de 41 à 60 % et une intensité et une fréquence maintenues, est associée à une amélioration du contre-la-montre.",
        "keywords": "affutage taper tapering endurance volume intensite frequence reduction performance duree jours avant competition",
    }
    for source in studies:
        reviewed = source["reviewed"]
        if not 1 <= reviewed["page"] <= len(records[source["id"]]["pages"]):
            raise ValueError(f"Page de référence invalide : {source['id']}")
        yield {
            "id": source["id"], "title": source["title"], "url": source["download_url"],
            "page": reviewed["page"], "text": reviewed["text"], "keywords": reviewed["keywords"],
            "attribution": source["attribution"],
            "audience": reviewed.get("audience"),
        }


class BgeM3Encoder:
    def embed(self, texts):
        payload = json.dumps({"model": "bge-m3", "input": list(texts), "truncate": False}).encode()
        request = Request("http://127.0.0.1:11434/api/embed", data=payload,
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=90) as response:
            yield from json.load(response)["embeddings"]


class DocumentSearch:
    def __init__(self, semantic=False, embedding_backend=None):
        passages = list(reviewed_passages())
        self.vocabulary = {word: i for i, word in enumerate(sorted(set.union(*(
            terms(item["text"] + " " + item["keywords"]) for item in passages
        ))))}
        self.client = QdrantClient(":memory:")
        self.encoder = None
        vectors = {}
        if semantic:
            backend = embedding_backend or os.getenv("RUNAI_SEARCH_ENCODER", "minilm")
            if backend == "bge-m3":
                self.encoder, dimension = BgeM3Encoder(), 1024
            elif backend == "minilm":
                from fastembed import TextEmbedding
                self.encoder = TextEmbedding(MODEL, cache_dir=str(ROOT / "model-cache"),
                                             local_files_only=True, threads=2)
                dimension = 384
            else:
                raise ValueError("Encodeur documentaire inconnu.")
            vectors["meaning"] = models.VectorParams(size=dimension, distance=models.Distance.COSINE)
            dense = iter(self.encoder.embed([
                item["text"] if item["id"] != "plos-resultats" else
                "Alléger l’entraînement avant une compétition. " + item["text"]
                for item in passages
            ]))
        self.client.create_collection(COLLECTION, vectors_config=vectors,
                                      sparse_vectors_config={"terms": models.SparseVectorParams()})
        self.client.upsert(COLLECTION, [
            models.PointStruct(id=i, vector={
                "terms": self.vector(terms(item["text"] + " " + item["keywords"])),
                **({"meaning": list(map(float, next(dense)))} if semantic else {}),
            }, payload=item)
            for i, item in enumerate(passages)
        ])

    def vector(self, words):
        indices = sorted(self.vocabulary[word] for word in words if word in self.vocabulary)
        return models.SparseVector(indices=indices, values=[1.0] * len(indices))

    def search(self, question):
        normalized = " ".join(re.findall(r"[a-z0-9]+", unicodedata.normalize(
            "NFKD", question.lower()).encode("ascii", "ignore").decode()))
        week = re.search(r"\b(?:semaine|week) (\d+)\b", normalized)
        session = re.search(r"\b(?:seance|run) (\d+)\b", normalized)
        if not session:
            ordinal = re.search(r"\b(premiere|deuxieme|troisieme) seance\b", normalized)
            session_number = {"premiere": 1, "deuxieme": 2, "troisieme": 3}.get(ordinal[1]) if ordinal else None
        else:
            session_number = int(session[1])
        words = terms(question)
        if words & {"plan", "programme"} and self.is_unsupported_plan(normalized):
            return []
        # The pilot exposes two topics. Avoid returning generic matches to
        # unsupported questions just because they mention running or a race.
        canadian = words & {"canada", "canadien", "neerlandais", "atletiekunie"}
        if canadian and not week:
            ids = ["canada-course-5km", "nhs-overview"] if "nhs" in words else ["canada-course-5km"]
            return self.passages_by_id(ids)
        if week:
            filters = [models.FieldCondition(key="week", match=models.MatchValue(value=int(week[1])))]
            if session_number:
                filters.append(models.FieldCondition(key="session", match=models.MatchValue(value=session_number)))
        elif words & {"affutage", "taper", "tapering"}:
            filters = [models.FieldCondition(key="id", match=models.MatchValue(value="plos-resultats"))]
        elif self.encoder is not None:
            query = list(map(float, next(self.encoder.embed([question]))))
            return [point.payload for point in self.client.query_points(
                COLLECTION, query=query, using="meaning",
                score_threshold=MIN_SIMILARITY, limit=3,
            ).points]
        else:
            return []
        vector = self.vector(words)
        if not vector.indices:
            return []
        return [point.payload for point in self.client.query_points(
            COLLECTION, query=vector, using="terms",
            query_filter=models.Filter(must=filters), limit=3,
        ).points]

    def passages_by_id(self, ids):
        points, _ = self.client.scroll(
            COLLECTION,
            scroll_filter=models.Filter(must=[
                models.FieldCondition(key="id", match=models.MatchAny(any=ids))
            ]),
            limit=len(ids),
        )
        passages = {point.payload["id"]: point.payload for point in points}
        return [passages[source_id] for source_id in ids if source_id in passages]

    @staticmethod
    def is_unsupported_plan(normalized):
        return bool(re.search(r"\b(?:semi marathon|marathon|10 km|10km|10k)\b", normalized))
