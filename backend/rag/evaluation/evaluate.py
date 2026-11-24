"""Run the reviewed retrieval/grounding baseline against a local RAG API."""

import argparse
import json
from pathlib import Path
import statistics
import urllib.error
import urllib.request


def run_case(base_url: str, case: dict, token: str | None) -> dict:
    body = json.dumps({"question": case["question"], "language": case.get("language", "auto")}).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{base_url.rstrip('/')}/v1/ask", body, headers)
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.loads(response.read())
    citations = result.get("citations", [])
    expected_source = case.get("expected_source_contains", "").casefold()
    expected_pages = set(case.get("expected_pages", []))
    matched = [
        index for index, citation in enumerate(citations, start=1)
        if expected_source in citation.get("source_key", "").casefold()
        and citation.get("page") in expected_pages
    ]
    return {
        "case_id": case["case_id"],
        "answerable": case.get("answerable"),
        "abstained": result.get("abstained", False),
        "citation_recall": float(bool(matched)) if case.get("answerable") else None,
        "reciprocal_rank": 1 / matched[0] if matched else 0.0 if case.get("answerable") else None,
        "citation_count": len(citations),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    parser.add_argument("--dataset", default=str(Path(__file__).with_name("baseline.jsonl")))
    args = parser.parse_args()
    cases = [json.loads(line) for line in Path(args.dataset).read_text(encoding="utf-8").splitlines() if line.strip()]
    cases = [case for case in cases if case.get("reviewed")]
    if not cases:
        raise SystemExit("No reviewed evaluation cases are available.")
    results = [run_case(args.url, case, args.token) for case in cases]
    answerable = [row for row in results if row["answerable"]]
    labels = {row["answerable"] for row in results}
    output = {
        "cases": results,
        "reviewed_cases": len(results),
        "recall_at_citations": statistics.mean(row["citation_recall"] for row in answerable) if answerable else None,
        "mrr": statistics.mean(row["reciprocal_rank"] for row in answerable) if answerable else None,
        "abstention_accuracy": statistics.mean(row["abstained"] == (not row["answerable"]) for row in results) if labels == {True, False} else None,
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
