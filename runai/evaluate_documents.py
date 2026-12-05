"""Run the pilot evaluation and emit JSON for manual answer review."""
import argparse
import json

from runai.document_search import ROOT, DocumentSearch
from runai.sourced_answer import answer_question


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", action="store_true", help="Call Ollama on the answer review subset")
    parser.add_argument("--encoder", choices=("minilm", "bge-m3"), default="minilm")
    args = parser.parse_args()
    search = DocumentSearch(semantic=True, embedding_backend=args.encoder)
    for filename in ("search_cases.json", "evaluation_cases.json"):
        for case in json.loads((ROOT / filename).read_text(encoding="utf-8")):
            hits = search.search(case["question"])
            checked = hits[:1] if case.get("top_only") else hits
            result = {
                "question": case["question"],
                "expected_ids": case["ids"],
                "found_ids": [hit["id"] for hit in hits],
                "retrieval_ok": [(hit["id"], hit["page"]) for hit in checked]
                == [(source, case["page"]) for source in case["ids"]],
            }
            if args.answers and "expected" in case:
                result["expected_answer"] = case["expected"]
                try:
                    answer, citations = answer_question(case["question"], hits)
                    result["answer"] = answer
                    result["citations"] = [
                        {"id": item["id"], "page": item["page"]} for item in citations
                    ]
                except (OSError, ValueError, KeyError) as error:
                    result["generation_error"] = str(error)
            print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
