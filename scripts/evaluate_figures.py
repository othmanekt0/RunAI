"""Pilot figure retrieval evaluation with held-out source documents."""
import argparse
import json
from math import log2
from pathlib import Path

import numpy as np

from runai.visual_retrieval import FigureSearch, standard

CASES = [
    ("train", "early weeks run walk programme timetable", "nhs-couch-to-5k:1"),
    ("train", "later weeks with the final runs in Couch to 5K", "nhs-couch-to-5k:2"),
    ("train", "timetable for the first weeks of alternating running and walking", "nhs-couch-to-5k:1"),
    ("train", "which chart shows the final sessions of the beginner programme", "nhs-couch-to-5k:2"),
    ("train", "tapering forest plot experimental and control time trial", "plos-affutage:8"),
    ("train", "diagram showing screening and selection of studies", "plos-affutage:7"),
    ("train", "oxygen uptake and economy forest plot", "plos-affutage:10"),
    ("train", "comparison of overload versus conventional taper", "plos-affutage:8"),
    ("validation", "where can I see the spread of foot strikes by running ability in the half marathon", "plos-semi:6"),
    ("validation", "chart with rearfoot and midfoot distribution", "plos-semi:6"),
    ("test", "graph of marathon runners hitting the wall by sex and age", "plos-marathon:12"),
    ("test", "where is the threshold for slowdown in marathon runners visualised", "plos-marathon:12"),
    ("test", "figure comparing hitting the wall by age, sex and ability level", "plos-marathon:12"),
    ("test", "show the share of runners hitting the marathon wall in the dataset", "plos-marathon:12"),
]


def metrics(ranks):
    return {"nDCG@5": round(sum(1 / log2(r + 1) for r in ranks if r <= 5) / len(ranks), 4),
            "MRR@10": round(sum(1 / r for r in ranks if r <= 10) / len(ranks), 4)}


def run(download=False):
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    engine = FigureSearch(download=download)
    reranker = TextCrossEncoder("Xenova/ms-marco-MiniLM-L-6-v2", threads=2,
                                cache_dir=str(Path(__file__).resolve().parents[1] / "corpus/model-cache"),
                                local_files_only=not download)
    entries = []
    for split, question, expected in CASES:
        caption, visual = engine.scores(question)
        cross = np.array(list(reranker.rerank(question, [figure.caption for figure in engine.figures])))
        matrix = np.stack([standard(caption), standard(visual), standard(cross)], axis=1)
        relevant = next(index for index, item in enumerate(engine.figures) if item.id == expected)
        entries.append((split, relevant, matrix))

    pairs = [
        matrix[relevant] - matrix[index]
        for split, relevant, matrix in entries if split == "train"
        for index in range(len(matrix)) if index != relevant
    ]
    differences = np.array(pairs)
    weights = np.zeros(3)
    for _ in range(250):
        probabilities = 1.0 / (1.0 + np.exp(np.clip(differences @ weights, -40, 40)))
        weights += .08 * (differences.T @ probabilities / len(differences) - .1 * weights)
        weights = np.maximum(weights, 0)

    methods = {"caption_only": np.array([1, 0, 0]), "hybrid": np.array([.75, .25, 0]),
               "pretrained_reranker": np.array([0, 0, 1]), "fitted_reranker": weights}
    report = {"labels": len(CASES), "training_pairs": len(pairs), "weights": weights.tolist(), "splits": {}}
    for split in ("train", "validation", "test"):
        group = [(relevant, matrix) for case_split, relevant, matrix in entries if case_split == split]
        report["splits"][split] = {name: metrics([
            int(np.flatnonzero(np.argsort(-(matrix @ coefficients), kind="stable") == relevant)[0]) + 1
            for relevant, matrix in group
        ]) for name, coefficients in methods.items()}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(run(args.download), indent=2)
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    print(result)
