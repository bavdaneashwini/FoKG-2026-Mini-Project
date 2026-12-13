"""Generate separate, validated GERBIL predictions for the FoKG team project."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from rdflib import Graph, Literal, RDF, URIRef, XSD

from evaluation_metrics import evaluate
from prediction import DEFAULT_STRATEGY, FactChecker, STRATEGIES, validate_triple

ROOT = Path(__file__).resolve().parent
REFERENCE_KG = ROOT / "datasets/reference-kg-v3.nt"
TRAIN_FILE = ROOT / "datasets/train-data-26.txt"
TEST_FILE = ROOT / "datasets/test-data-26.txt"
TRUTH_VALUE = URIRef("http://swc2017.aksw.org/hasTruthValue")
SUBMISSION_DIR = (ROOT / "resultFile").resolve()
BASELINE_DIR = (ROOT / "experiments/redirect_evaluation/baseline").resolve()
GERBIL_RESULTS = ROOT / "experiments/redirect_evaluation/reports/gerbil_results.json"
OUTPUT_NAMES = ("result_train.ttl", "result.ttl")


@dataclass(frozen=True)
class Claim:
    statement_id: URIRef
    triple: tuple
    label: int | None


def load_claims(path, labeled):
    graph = Graph().parse(path, format="nt")
    claims = []
    for statement in sorted(graph.subjects(RDF.type, RDF.Statement, unique=True), key=str):
        terms = [graph.value(statement, part, any=False) for part in (RDF.subject, RDF.predicate, RDF.object)]
        if not isinstance(statement, URIRef) or not all(isinstance(term, URIRef) for term in terms):
            raise ValueError(f"Expected RDF identifiers for {statement}")
        label = None
        if labeled:
            value = graph.value(statement, TRUTH_VALUE, any=False)
            if value is None or float(value) not in (0.0, 1.0):
                raise ValueError(f"Expected a binary truth label for {statement}")
            label = int(float(value))
        claims.append(Claim(statement, validate_triple(*terms), label))
    if not claims:
        raise ValueError(f"No statements in {path}")
    return claims


def read_predictions(path):
    graph = Graph().parse(path, format="nt")
    scores = {}
    for statement, predicate, value in graph:
        if (not isinstance(statement, URIRef) or predicate != TRUTH_VALUE or
                not isinstance(value, Literal) or value.datatype != XSD.double or
                not 0 <= float(value) <= 1 or statement in scores):
            raise ValueError(f"Invalid GERBIL prediction for {statement}")
        scores[statement] = float(value)
    return scores


def serialize_predictions(claims, scores):
    if len(claims) != len(scores) or len({claim.statement_id for claim in claims}) != len(claims):
        raise ValueError("Expected one score per distinct statement in a single split")
    expected = {claim.statement_id: float(score) for claim, score in zip(claims, scores)}
    if any(not 0 <= score <= 1 for score in expected.values()):
        raise ValueError("Expected finite scores between zero and one")
    content = "".join(
        f'<{statement}> <{TRUTH_VALUE}> "{score}"^^<{XSD.double}> .\n'
        for statement, score in expected.items()
    ).encode("utf-8")
    return expected, content


def write_predictions(path, claims, scores, *, verified_submission=False):
    path = Path(path).resolve()
    if path == BASELINE_DIR or BASELINE_DIR in path.parents:
        raise ValueError("The archived exact-lookup predictions are read-only")
    if path == SUBMISSION_DIR or SUBMISSION_DIR in path.parents:
        if not (verified_submission and path.parent == SUBMISSION_DIR and path.name in OUTPUT_NAMES):
            raise ValueError("Use the default strategy to regenerate the verified files in resultFile/")
    expected, content = serialize_predictions(claims, scores)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
        if read_predictions(temporary) != expected:
            raise ValueError(f"Prediction round-trip failed for {path.name}")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f"Saved and validated {len(expected)} predictions in {path}")


def score_claims(checker, claims, strategy=DEFAULT_STRATEGY):
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy {strategy}")
    return [
        checker.predict(*claim.triple, redirects=strategy != "exact").scores[strategy]
        for claim in claims
    ]


def submission_hashes():
    splits = json.loads(GERBIL_RESULTS.read_text(encoding="utf-8"))["splits"]
    return {
        Path(entry["integrated"]["prediction_file"]).name: entry["integrated"]["local_prediction_sha256"]
        for entry in splits
    }


def main(default_output=None, default_strategy=DEFAULT_STRATEGY, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=STRATEGIES, default=default_strategy)
    parser.add_argument("--output-dir", type=Path, default=default_output)
    args = parser.parse_args(argv)
    if args.output_dir is not None:
        output = args.output_dir
    elif args.strategy == DEFAULT_STRATEGY:
        output = SUBMISSION_DIR
    else:
        output = ROOT / "experiments/redirect_evaluation/predictions" / args.strategy
    output = output.resolve()
    official = output == SUBMISSION_DIR
    if SUBMISSION_DIR in output.parents or (official and args.strategy != DEFAULT_STRATEGY):
        parser.error("resultFile/ is reserved for the verified default strategy")
    train, test = load_claims(TRAIN_FILE, True), load_claims(TEST_FILE, False)
    print("Loading enriched reference graph...")
    checker = FactChecker(Graph().parse(REFERENCE_KG, format="nt"))
    print(f"Graph triples: {len(checker.graph):,}")
    training_scores = score_claims(checker, train, args.strategy)
    testing_scores = score_claims(checker, test, args.strategy)
    result = evaluate([claim.label for claim in train], training_scores)
    print(f"Labeled training claims: {len(train):,} | Unlabeled test claims: {len(test):,}")
    for key in ("accuracy", "precision", "recall", "f1", "roc_auc", "confusion_matrix"):
        print(f"{key}: {result[key]}")
    print("Training performance by predicate:")
    for predicate in sorted({claim.triple[1] for claim in train}):
        subset = [(claim.label, score) for claim, score in zip(train, training_scores) if claim.triple[1] == predicate]
        labels, scores = zip(*subset)
        metrics = evaluate(labels, scores)
        auc = f"{metrics['roc_auc']:.4f}" if metrics["roc_auc"] is not None else "undefined"
        print(f"  {predicate}: n={metrics['claims']}, TP={metrics['tp']}, FP={metrics['fp']}, "
              f"FN={metrics['fn']}, TN={metrics['tn']}, ROC-AUC={auc}")
    splits = list(zip(OUTPUT_NAMES, (train, test), (training_scores, testing_scores), strict=True))
    if official:
        expected = submission_hashes()
        for name, claims, scores in splits:
            _, content = serialize_predictions(claims, scores)
            if sha256(content).hexdigest() != expected.get(name):
                raise ValueError(f"{name} does not match the recorded GERBIL submission. Use --output-dir for other inputs.")
    for name, claims, scores in splits:
        write_predictions(output / name, claims, scores, verified_submission=official)


if __name__ == "__main__":
    main()
