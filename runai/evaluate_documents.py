"""Run the pilot evaluation and emit JSON for manual answer review."""
import argparse
import json
import re

from runai.document_search import ROOT, DocumentSearch
from runai.sourced_answer import NO_ANSWER, answer_question


def check_answers(search, filename="answer_checks.json"):
    cases = json.loads((ROOT / filename).read_text(encoding="utf-8"))
    successes = 0
    stats = {key: {"passed": 0, "total": 0} for key in
             ("retrieval", "citations_on_answerable", "facts_on_answerable", "abstention")}
    for case in cases:
        hits = search.search(case["question"])
        expected = case["citations"]
        result = {
            "question": case["question"], "expected": case["expected"],
            "found_ids": [hit["id"] for hit in hits],
            "retrieval_ok": set(expected) <= {hit["id"] for hit in hits} if expected else None,
        }
        try:
            answer, citations = answer_question(case["question"], hits)
            result["answer"] = answer
            result["citations"] = {hit["id"]: hit["page"] for hit in citations}
            result["evidence"] = [
                {key: hit[key] for key in ("id", "page", "url", "text")} for hit in citations
            ]
            result["citations_ok"] = result["citations"] == expected
            result["answer_ok"] = (
                answer != NO_ANSWER and all(re.search(pattern, answer, re.I) for pattern in case["facts"])
                if expected else answer == NO_ANSWER
            )
            successes += result["citations_ok"] and result["answer_ok"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            result["generation_error"] = str(error)
        checks = {
            "retrieval": result["retrieval_ok"],
            "citations_on_answerable": result.get("citations_ok", False),
            "facts_on_answerable": result.get("answer_ok", False),
        } if expected else {
            "abstention": result.get("answer_ok", False) and result.get("citations_ok", False),
        }
        for key, passed in checks.items():
            stats[key]["total"] += 1
            stats[key]["passed"] += bool(passed)
        print(json.dumps(result, ensure_ascii=True), flush=True)
    print(json.dumps({"suite": filename, "passed": successes, "total": len(cases), "metrics": stats}))
    return int(successes != len(cases))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", action="store_true", help="Call Ollama on the answer review subset")
    parser.add_argument("--encoder", choices=("minilm", "bge-m3"), default="minilm")
    parser.add_argument("--answer-checks", action="store_true", help="Score citations, facts and abstention on new cases")
    parser.add_argument("--holdout", action="store_true", help="Score only the additional challenge questions")
    args = parser.parse_args()
    search = DocumentSearch(semantic=True, embedding_backend=args.encoder)
    if args.holdout:
        return check_answers(search, "answer_holdout.json")
    if args.answer_checks:
        return check_answers(search)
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
    raise SystemExit(main())
