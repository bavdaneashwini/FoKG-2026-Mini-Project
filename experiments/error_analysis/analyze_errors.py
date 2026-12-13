"""Reproduce the exact baseline, diagnose errors, and evaluate path evidence."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

from evaluate_paths import (
    INNER_FOLDS, MIN_POSITIVE_SUBJECTS, MIN_RULE_CONFIDENCE, OUTER_FOLDS,
    PROMOTION_THRESHOLDS, SEED, Example, cross_validate, fold_statistics, metrics,
)
from graph_evidence import (
    ALIAS_PROPERTIES, GraphEvidence, direction, eligible, load_claims,
    load_reference_scores, path_triples,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SAMPLE_LIMIT = 5


def json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def save_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def save_csv(path: Path, rows: list[dict], columns) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows(rows)


def describe_rule(rule) -> dict:
    return {
        "target_predicate": rule.target,
        "hops": [{"predicate": hop.predicate, "forward": hop.forward} for hop in rule.pattern],
        "confidence": rule.confidence,
        "positive_training_ids": rule.positive_ids,
        "negative_training_ids": rule.negative_ids,
    }


def explain_error(index, claim, paths) -> dict:
    alternatives = index.alternative_objects(claim)
    counts = Counter()
    samples = {key: [] for key in (">>", "><", "<>", "<<")}
    for pattern in sorted(paths, key=lambda pattern: (not eligible(pattern), pattern)):
        evidence = paths[pattern]
        traversal = direction(pattern)
        counts[traversal] += evidence.count
        if len(samples[traversal]) < SAMPLE_LIMIT:
            samples[traversal].append({
                "triples": path_triples(claim, pattern, evidence.intermediate),
                "eligible_for_rules": eligible(pattern),
                "paths_with_same_pattern": evidence.count,
            })

    return {
        "subject_in_graph": claim.subject in index.entities,
        "predicate_in_graph": claim.predicate in index.predicates,
        "object_in_graph": claim.object in index.entities,
        "other_objects_for_subject_predicate": len(alternatives),
        "alternative_objects_sample": json_text(alternatives[:SAMPLE_LIMIT]),
        "two_hop_forward_forward": counts[">>"],
        "two_hop_forward_inverse": counts["><"],
        "two_hop_inverse_forward": counts["<>"],
        "two_hop_inverse_inverse": counts["<<"],
        "eligible_path_patterns": sum(eligible(pattern) for pattern in paths),
        "two_hop_evidence_sample": json_text(samples),
        "subject_alias_links_sample": json_text(index.alias_links(claim.subject)[:SAMPLE_LIMIT]),
        "object_alias_links_sample": json_text(index.alias_links(claim.object)[:SAMPLE_LIMIT]),
        "subject_name_records_sample": json_text(sorted(index.alias_records.get(claim.subject, ()))[:SAMPLE_LIMIT]),
        "object_name_records_sample": json_text(sorted(index.alias_records.get(claim.object, ()))[:SAMPLE_LIMIT]),
    }


ERROR_COLUMNS = (
    "subject_in_graph", "predicate_in_graph", "object_in_graph",
    "other_objects_for_subject_predicate", "alternative_objects_sample",
    "two_hop_forward_forward", "two_hop_forward_inverse", "two_hop_inverse_forward", "two_hop_inverse_inverse",
    "eligible_path_patterns", "two_hop_evidence_sample", "subject_alias_links_sample", "object_alias_links_sample",
    "subject_name_records_sample", "object_name_records_sample",
)


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def analyze(graph_path: Path, claims_path: Path, reference_path: Path | None, output: Path) -> dict:
    claims = load_claims(claims_path)
    targets = {term for claim in claims for term in (claim.subject, claim.object)}
    print(f"Indexing RDF edges around {len(targets):,} entities in {len(claims):,} labeled claims.")
    index = GraphEvidence.read(graph_path, targets)
    exact = [int(index.exact_match(claim)) for claim in claims]
    reference_matches = None
    if reference_path is not None:
        reference = load_reference_scores(reference_path)
        actual = dict(zip((claim.statement_id for claim in claims), exact))
        if reference != actual:
            mismatch_count = sum(reference.get(key) != actual.get(key) for key in reference.keys() | actual.keys())
            raise ValueError(f"{mismatch_count} exact scores or IDs differ from the saved baseline.")
        reference_matches = len(actual)
    print(f"Read {index.triple_count:,} RDF triples. Extracting paths and fitting nested cross-validation.")

    paths = [index.two_hop_paths(claim) if not match else {} for claim, match in zip(claims, exact)]
    examples = [
        Example(claim, bool(match), frozenset(pattern for pattern in evidence if eligible(pattern)))
        for claim, match, evidence in zip(claims, exact, paths)
    ]
    predictions, classes, folds = cross_validate(examples)
    scores = [prediction.score for prediction in predictions]
    labels = [claim.label for claim in claims]

    def compare(indices):
        y = [labels[i] for i in indices]
        old = [exact[i] for i in indices]
        return {
            "exact": metrics(y, old, old),
            "paths": metrics(y, [classes[i] for i in indices], [scores[i] for i in indices]),
        }

    overall = compare(range(len(claims)))
    per_predicate = []
    predicate_groups = {}
    for predicate in sorted({claim.predicate for claim in claims}):
        result = compare([i for i, claim in enumerate(claims) if claim.predicate == predicate])
        predicate_groups[predicate] = result
        for model, result_metrics in result.items():
            per_predicate.append({"predicate": predicate, "model": model, **result_metrics})

    fold_by_claim = {i: fold for fold in folds for i in fold.validation}
    fold_metrics = {}
    audit = []
    for fold in folds:
        result = compare(fold.validation)
        fold_metrics[fold.number] = result
        audit.append({
            "fold": fold.number, "stratification": fold.stratification, "fit_claims": len(fold.fit),
            "validation_claims": len(fold.validation), "promotion_threshold": fold.threshold,
            "inner_threshold_trials": fold.threshold_trials, "rules": [describe_rule(rule) for rule in fold.rules],
        })

    prediction_rows, errors = [], []
    alias_probe = {0: Counter(), 1: Counter()}
    for i, (claim, prediction) in enumerate(zip(claims, predictions)):
        fold = fold_by_claim[i]
        rule = prediction.rule
        aliases = index.alias_substitutions(claim) if not exact[i] else []
        if not exact[i]:
            alias_probe[claim.label]["claims_checked"] += 1
            alias_probe[claim.label]["claims_with_substitution"] += bool(aliases)
        row = {
            "statement_id": claim.statement_id, "subject": claim.subject, "predicate": claim.predicate,
            "object": claim.object, "label": claim.label, "fold": fold.number, "exact_prediction": exact[i],
            "path_score": prediction.score, "path_prediction": classes[i], "promotion_threshold": fold.threshold,
            "matched_rule": json_text(describe_rule(rule)) if rule else "",
            "matched_rule_evidence": json_text(path_triples(claim, rule.pattern, paths[i][rule.pattern].intermediate)) if rule else "",
            "alias_substitution_matches": len(aliases),
            "alias_substitution_evidence_sample": json_text(aliases[:SAMPLE_LIMIT]),
        }
        prediction_rows.append(row)
        if exact[i] != claim.label:
            error_paths = index.two_hop_paths(claim) if exact[i] else paths[i]
            errors.append({
                **row, "error": "false_negative" if claim.label == 1 else "false_positive",
                **explain_error(index, claim, error_paths),
            })

    error_summary = {}
    for name in ("false_negative", "false_positive"):
        rows = [row for row in errors if row["error"] == name]
        error_summary[name] = {
            "claims": len(rows),
            "with_missing_terms": sum(not (row["subject_in_graph"] and row["predicate_in_graph"] and row["object_in_graph"]) for row in rows),
            "with_other_objects": sum(row["other_objects_for_subject_predicate"] > 0 for row in rows),
            "with_forward_two_hop_path": sum(row["two_hop_forward_forward"] > 0 for row in rows),
            "with_inverse_two_hop_path": sum(
                row["two_hop_forward_inverse"] + row["two_hop_inverse_forward"] + row["two_hop_inverse_inverse"] > 0
                for row in rows
            ),
            "with_eligible_path_pattern": sum(row["eligible_path_patterns"] > 0 for row in rows),
            "with_alias_substitution": sum(row["alias_substitution_matches"] > 0 for row in rows),
        }

    summary = {
        "inputs": {
            name: {"file": path.name, "sha256": sha256(path)}
            for name, path in (("graph", graph_path), ("labeled_claims", claims_path), ("reference_scores", reference_path))
            if path is not None
        },
        "graph_triples_read": index.triple_count,
        "reference_scores_matched": reference_matches,
        "confusion_matrix_order": {"actual_rows": [0, 1], "predicted_columns": [0, 1]},
        "protocol": {
            "outer_folds": OUTER_FOLDS, "inner_folds": INNER_FOLDS, "seed": SEED,
            "minimum_positive_subjects": MIN_POSITIVE_SUBJECTS, "minimum_rule_confidence": MIN_RULE_CONFIDENCE,
            "threshold_grid": PROMOTION_THRESHOLDS, "evidence_samples_per_category": SAMPLE_LIMIT,
        },
        "overall": overall,
        "per_predicate": predicate_groups,
        "fold_metrics": fold_metrics,
        "fold_mean_and_sample_sd": {
            model: fold_statistics([result[model] for result in fold_metrics.values()])
            for model in overall
        },
        "error_evidence": error_summary,
        "alias_and_name_properties": {
            name: {"in_graph": index.alias_counts[name], "touching_claim_endpoints": index.alias_counts_touching_targets[name]}
            for name in sorted(ALIAS_PROPERTIES)
        },
        "alias_probe_on_exact_misses": {str(label): dict(counts) for label, counts in alias_probe.items()},
        "path_decisions_on_exact_misses": {
            "ranked_true_claims": sum(score > 0 and not old and y for score, old, y in zip(scores, exact, labels)),
            "ranked_false_claims": sum(score > 0 and not old and not y for score, old, y in zip(scores, exact, labels)),
            "promoted_true_claims": sum(new and not old and y for new, old, y in zip(classes, exact, labels)),
            "promoted_false_claims": sum(new and not old and not y for new, old, y in zip(classes, exact, labels)),
        },
    }
    output.mkdir(parents=True, exist_ok=True)
    save_json(output / "summary.json", summary)
    save_json(output / "fold_rules.json", audit)
    save_csv(output / "out_of_fold_predictions.csv", prediction_rows, prediction_rows[0])
    save_csv(output / "incorrect_predictions.csv", errors, [*prediction_rows[0], "error", *ERROR_COLUMNS])
    save_csv(output / "per_predicate.csv", per_predicate, per_predicate[0])
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", type=Path, default=ROOT / "datasets/reference-kg-v3.nt")
    parser.add_argument("--claims", type=Path, default=ROOT / "datasets/train-data-26.txt")
    baseline = parser.add_mutually_exclusive_group()
    baseline.add_argument("--reference-scores", type=Path,
                          default=ROOT / "experiments/redirect_evaluation/baseline/result_train.ttl")
    baseline.add_argument("--skip-reference-check", action="store_true", help="Use for different labeled claims without saved scores.")
    args = parser.parse_args()
    output = HERE / "outputs"
    summary = analyze(args.graph, args.claims, None if args.skip_reference_check else args.reference_scores, output)
    print(json.dumps(summary["overall"], indent=2))
    print(f"Wrote experiment outputs to {output}")


if __name__ == "__main__":
    main()
