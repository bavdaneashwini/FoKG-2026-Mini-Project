"""Reproduce the two course splits and report V3 redirect experiments offline."""

import csv
import hashlib
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter

from rdflib import Graph
from sklearn.model_selection import StratifiedGroupKFold

from evaluation_metrics import evaluate
from factCheck import BASELINE_DIR, ROOT, REFERENCE_KG, TRAIN_FILE, TEST_FILE, load_claims, read_predictions, write_predictions
from prediction import FactChecker, STRATEGIES

HERE = Path(__file__).resolve().parent
REPORTS = HERE / "reports"
HISTORY = ROOT / "experiments/error_analysis/outputs"
HISTORICAL = "two_hop"
APPROACHES = {**STRATEGIES, HISTORICAL: "Historical two-hop rules"}
SCOPES = {
    **dict.fromkeys(STRATEGIES, "Labeled benchmark, exploratory"),
    HISTORICAL: "Five-fold held-out predictions",
}


def file_hash(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def memory():
    if os.name == "nt":
        from ctypes import Structure, WinDLL, byref, c_size_t, c_void_p, sizeof, wintypes

        class Counters(Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (key, c_size_t) for key in ("peak", "resident", "pool_peak", "pool", "nonpage_peak", "nonpage",
                                            "pagefile", "pagefile_peak", "private")
            ]

        counters = Counters()
        counters.size = sizeof(counters)
        if WinDLL("psapi").GetProcessMemoryInfo(c_void_p(-1), byref(counters), counters.size):
            return {"resident_bytes": counters.resident, "peak_resident_bytes": counters.peak,
                    "private_commit_bytes": counters.private}
        return {}
    import resource
    import sys

    return {"peak_resident_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)}


def read_history():
    with (HISTORY / "out_of_fold_predictions.csv").open(encoding="utf-8", newline="") as file:
        return {row["statement_id"]: row for row in csv.DictReader(file)}


def scan(checker, claims, history=None):
    rows = []
    evidence_times, exact_times = [], []
    for claim in claims:
        start = perf_counter()
        exact = checker.predict(*claim.triple, redirects=False)
        exact_times.append((perf_counter() - start) * 1000)
        start = perf_counter()
        prediction = checker.predict(*claim.triple)
        evidence_times.append((perf_counter() - start) * 1000)
        row = dict(statement_id=claim.statement_id, subject=claim.triple[0], predicate=claim.triple[1],
                   object=claim.triple[2], label=claim.label, decisions=prediction.scores.copy(),
                   scores=prediction.scores.copy(), verification=prediction.status,
                   evidence=[item.as_dict() for item in prediction.evidence],
                   cycle=prediction.cycle, ambiguous=prediction.ambiguous, truncated=prediction.truncated)
        if prediction.exact:
            row["evidence"] = [{"matching_triple": claim.triple, "substitution": "exact",
                                "subject_steps": [], "object_steps": []}]
        if history is not None:
            old = history[str(claim.statement_id)]
            historical_claim = tuple(old[field] for field in ("subject", "predicate", "object"))
            if historical_claim != tuple(map(str, claim.triple)) or int(old["label"]) != claim.label or int(old["exact_prediction"]) != exact.exact:
                raise ValueError(f"Historical result mismatch for {claim.statement_id}")
            row["decisions"][HISTORICAL] = int(old["path_prediction"])
            row["scores"][HISTORICAL] = float(old["path_score"])
            row["historical_path"] = json.loads(old["matched_rule_evidence"] or "[]")
        if claim.label is not None and (not prediction.exact or not claim.label):
            row["alternative_objects"] = checker.alternative_objects(claim.triple)
        rows.append(row)
    latency = {}
    for name, times in (("exact", exact_times), ("redirects_shared", evidence_times)):
        latency[name] = {"samples": len(times), "median_ms": median(times),
                         "p95_ms": sorted(times)[(95 * len(times) + 99) // 100 - 1]}
    return rows, latency


def comparison(rows):
    labels = [row["label"] for row in rows]
    return {
        model: evaluate(labels, [row["decisions"][model] for row in rows], [row["scores"][model] for row in rows],
                        [row["decisions"]["exact"] for row in rows])
        for model in APPROACHES
    }


def entity_groups(rows):
    """Put claims in the same group when their endpoints connect through other claims."""
    parent = {}

    def find(node):
        while node in parent:
            node = parent[node]
        return node

    for row in rows:
        subject, object_ = find(row["subject"]), find(row["object"])
        if subject != object_:
            parent[object_] = subject
    groups = [str(find(row["subject"])) for row in rows]
    if len(set(groups)) < 5:
        return {"components": len(set(groups)), "folds": [], "reason": "Fewer than five disjoint groups"}
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=2026)
    labels = [row["label"] for row in rows]
    folds = []
    for number, (fit, review) in enumerate(splitter.split(rows, labels, groups), start=1):
        def entities(indices):
            return {row[role] for i in indices for row in (rows[i],) for role in ("subject", "object")}
        overlap = len(entities(fit) & entities(review))
        if overlap:
            raise RuntimeError("Entity overlap in grouped partition")
        results = comparison([rows[i] for i in review])
        folds.append({"fold": number, "reference_claims": len(fit), "evaluated_claims": len(review),
                      "entity_overlap": overlap, "metrics": {key: results[key] for key in STRATEGIES}})
    return {"components": len(set(groups)), "folds": folds,
            "scope": "Fixed-rule diagnostic partitions on the same enriched snapshot and previously explored labels"}


def write_json(name, data):
    (REPORTS / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(name, rows):
    with (REPORTS / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def tabular(row, have_labels):
    plain = {key: row[key] for key in ("statement_id", "subject", "predicate", "object")}
    if have_labels:
        plain["ground_truth"] = row["label"]
    plain.update(row["decisions"])
    plain["verification"] = row["verification"]
    return plain


def main():
    protected = {
        name: {"bytes_sha256": file_hash(BASELINE_DIR / name)}
        for name in ("result_train.ttl", "result.ttl")
    }
    history = read_history()
    train, test = load_claims(TRAIN_FILE, True), load_claims(TEST_FILE, False)
    if len(history) != len(train) or len(train) != 765 or len(test) != 327:
        raise ValueError("Unexpected course split counts")
    before_load = memory()
    start = perf_counter()
    print("Loading the reference RDF graph...")
    graph = Graph().parse(REFERENCE_KG, format="nt")
    parse_seconds = perf_counter() - start
    after_graph = memory()
    start = perf_counter()
    checker = FactChecker(graph)
    index_seconds = perf_counter() - start
    after_index = memory()
    print(f"Loaded {len(graph):,} triples. Comparing labeled and unlabeled claims separately.")
    training, train_latency = scan(checker, train, history)
    testing, test_latency = scan(checker, test)

    for rows, reference in ((training, "result_train.ttl"), (testing, "result.ttl")):
        observed = {row["statement_id"]: row["decisions"]["exact"] for row in rows}
        if read_predictions(BASELINE_DIR / reference) != observed:
            raise ValueError(f"Exact baseline differs from {reference}")
        protected[reference]["verified_predictions"] = len(observed)

    predicates = sorted({row["predicate"] for row in training})
    by_predicate = {
        str(predicate): comparison([row for row in training if row["predicate"] == predicate])
        for predicate in predicates
    }
    results = comparison(training)
    candidates = []
    for row in training:
        previous = json.loads(history[str(row["statement_id"])]["alias_substitution_evidence_sample"])
        if row["label"] == 1 and not row["decisions"]["exact"] and previous:
            candidates.append({**row, "previous_one_step_evidence": previous})
    errors = [row for row in training if any(value != row["label"] for value in row["decisions"].values())]
    test_changes = {
        model: {
            "claims": len(testing),
            "changed": sum(row["decisions"][model] != row["decisions"]["exact"] for row in testing),
            "new_positive": sum(row["decisions"][model] > row["decisions"]["exact"] for row in testing),
        }
        for model in STRATEGIES
    }
    report = {
        "approaches": {key: {"name": name, "scope": SCOPES[key]} for key, name in APPROACHES.items()},
        "dataset": {"labeled": len(train), "unlabeled": len(test), "triples": len(graph),
                    "predicates": len(predicates), "redirect_sources": len(checker.forward)},
        "source_sha256": {path.name: file_hash(path) for path in (REFERENCE_KG, TRAIN_FILE, TEST_FILE)},
        "original_outputs": protected, "overall": results, "by_predicate": by_predicate,
        "test_changes": test_changes, "previous_redirect_candidates": len(candidates),
        "entity_group_diagnostics": entity_groups(training),
        "performance": {"graph_load_seconds": parse_seconds, "redirect_index_seconds": index_seconds,
                        "before_load": before_load, "after_graph": after_graph, "after_indexes": after_index,
                        "train_latency": train_latency, "test_latency": test_latency},
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    write_json("summary.json", report)
    write_json("errors.json", errors)
    write_json("redirect_candidates.json", candidates)
    compact = ("claims", "positives", "negatives", "accuracy", "precision", "recall", "f1",
               "roc_auc", "tn", "fp", "fn", "tp", "recovered", "introduced_errors")
    write_csv("metrics.csv", [
        {"predicate": predicate, "approach": model, "evaluation_scope": SCOPES[model],
         **{key: metrics[key] for key in compact}}
        for predicate, group in [("all", results), *by_predicate.items()]
        for model, metrics in group.items()
    ])
    write_csv("errors.csv", [
        {**tabular(row, True), "supporting_evidence": json.dumps(row["evidence"], ensure_ascii=False),
         "alternative_objects": json.dumps(row.get("alternative_objects", []), ensure_ascii=False),
         "historical_path": json.dumps(row["historical_path"], ensure_ascii=False)}
        for row in errors
    ])
    write_csv("test_predictions.csv", [tabular(row, False) for row in testing])
    for model in STRATEGIES:
        destination = HERE / "predictions" / model
        write_predictions(destination / "result_train.ttl", train, [row["decisions"][model] for row in training])
        write_predictions(destination / "result.ttl", test, [row["decisions"][model] for row in testing])
    if any(file_hash(BASELINE_DIR / name) != record["bytes_sha256"] for name, record in protected.items()):
        raise RuntimeError("Original benchmark output changed")
    print(json.dumps({key: {metric: value for metric, value in data.items() if metric != "roc"}
                      for key, data in results.items()}, indent=2))
    print(f"Reports written to {REPORTS}")


if __name__ == "__main__":
    main()
