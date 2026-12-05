"""Prepare a review queue from the existing pilot queries and vetted passages."""
import argparse
import csv
import json
from pathlib import Path

from runai.document_search import ROOT, reviewed_passages


def document_family(identifier):
    if identifier.startswith("nhs-"):
        return "nhs-couch-to-5k"
    if identifier == "plos-resultats":
        return "plos-affutage"
    return identifier


def partition(family):
    return {"plos-semi": "test", "plos-marathon": "test", "nurmi": "validation"}.get(family, "train")


def candidate_pairs(queries, passages):
    for index, case in enumerate(queries, 1):
        relevant = set(case["ids"])
        partitions = {partition(document_family(identifier)) for identifier in relevant}
        split = next(iter(partitions)) if len(partitions) == 1 else "validation" if not partitions else "mixed"
        for passage in passages:
            family = document_family(passage["id"])
            source_partition = partition(family)
            yield {
                "query_id": index, "query_split": split, "source_split": source_partition,
                "same_split": "yes" if source_partition == split else "no",
                "question": case["question"], "passage_id": passage["id"], "document_family": family,
                "page": passage["page"], "source": passage["url"],
                "pilot_label": int(passage["id"] in relevant),
                "human_label": "", "reviewed": "no",
            }


def run(output):
    cases = [case for name in ("search_cases.json", "evaluation_cases.json")
             for case in json.loads((ROOT / name).read_text(encoding="utf-8"))]
    rows = list(candidate_pairs(cases, list(reviewed_passages())))
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} candidates; 0 new human judgments.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
