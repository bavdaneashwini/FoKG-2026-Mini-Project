"""Read generated evaluation data and filter records for the Flask views."""

import csv
from functools import lru_cache
import io
import json
from pathlib import Path

from prediction import DEFAULT_STRATEGY

REPORT_DIR = Path(__file__).resolve().parent / "experiments/redirect_evaluation/reports"
DOWNLOADS = {
    "summary.json", "metrics.csv", "errors.json", "errors.csv",
    "redirect_candidates.json", "test_predictions.csv", "gerbil_results.json",
}
CATEGORIES = {
    "all": "All errors",
    "fp": "False positives",
    "fn": "False negatives",
}


@lru_cache(maxsize=12)
def _read(path, modified, size):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def report(name):
    path = REPORT_DIR / name
    try:
        identity = path.stat()
        return _read(path, identity.st_mtime_ns, identity.st_size)
    except (OSError, ValueError):
        return None


def display_name(identifier):
    return str(identifier).rsplit("/", 1)[-1].rsplit("#", 1)[-1].replace("_", " ")


def error_selection(data, predicate, category, query):
    filtered = []
    for row in data:
        decision = row["decisions"][DEFAULT_STRATEGY]
        if decision == row["label"] or (predicate != "all" and row["predicate"] != predicate):
            continue
        error = "fp" if decision else "fn"
        if category != "all" and category != error:
            continue
        if query and not any(query in row[key].casefold() for key in ("statement_id", "subject", "predicate", "object")):
            continue
        evidence = [item for item in row["evidence"]
                    if len(item["subject_steps"]) + len(item["object_steps"]) <= 1]
        if row["decisions"]["exact"]:
            method = "exact_match"
        elif decision:
            method = "redirect_evidence"
        elif evidence or row["truncated"]:
            method = "ambiguous_evidence"
        else:
            method = "insufficient_evidence"
        filtered.append({**row, "decision": decision, "error": error, "method": method, "evidence": evidence})
    return filtered


def make_csv(rows, columns):
    file = io.StringIO(newline="")
    writer = csv.DictWriter(file, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return file.getvalue()
