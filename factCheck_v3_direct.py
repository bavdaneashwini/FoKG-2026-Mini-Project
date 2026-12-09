
"""
Fact Checker V3.1 - FoKG 2026

Direct knowledge graph membership baseline.

Uses the enriched reference KG.
No internet requests.
No TransE retraining.
No classifier training.

External DBpedia knowledge must be permitted
under the course rules.
"""

import os

import numpy as np

from rdflib import Graph, RDF, URIRef, XSD

from sklearn.metrics import (
    roc_auc_score,
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)


# ============================================================
# CONFIGURATION
# ============================================================

REFERENCE_KG = "datasets/reference-kg-v3.nt"

TRAIN_FILE = "datasets/train-data-26.txt"
TEST_FILE = "datasets/test-data-26.txt"

OUTPUT_DIR = "experiments/v3_direct"

TRAIN_RESULT = os.path.join(
    OUTPUT_DIR,
    "result_train.ttl"
)

TEST_RESULT = os.path.join(
    OUTPUT_DIR,
    "result.ttl"
)

TRUTH_VALUE = URIRef(
    "http://swc2017.aksw.org/hasTruthValue"
)

os.makedirs(OUTPUT_DIR, exist_ok=True)

print("=" * 80)
print("FACT CHECKER V3.1 - DIRECT KG BASELINE")
print("=" * 80)


# ============================================================
# 1. LOAD DATASETS
# ============================================================

def load_facts(path, load_truth=True):

    graph = Graph()
    graph.parse(path, format="nt")

    facts = []

    for stmt in graph.subjects(
        RDF.type,
        RDF.Statement
    ):

        s = graph.value(stmt, RDF.subject)
        p = graph.value(stmt, RDF.predicate)
        o = graph.value(stmt, RDF.object)

        if s is None or p is None or o is None:

            raise ValueError(
                f"Incomplete statement: {stmt}"
            )

        label = None

        if load_truth:

            truth = graph.value(
                stmt,
                TRUTH_VALUE
            )

            if truth is None:

                raise ValueError(
                    f"Missing truth value: {stmt}"
                )

            label = float(truth)

            if label not in (0.0, 1.0):

                raise ValueError(
                    f"Invalid label: {label}"
                )

        facts.append((
            str(stmt),
            str(s),
            str(p),
            str(o),
            label
        ))

    return sorted(
        facts,
        key=lambda fact: fact[0]
    )


print("\n[1] Loading datasets...")

train_facts = load_facts(
    TRAIN_FILE,
    load_truth=True
)

test_facts = load_facts(
    TEST_FILE,
    load_truth=False
)

print("Training facts:", len(train_facts))
print("Testing facts:", len(test_facts))

assert len(train_facts) == 765
assert len(test_facts) == 327


# ============================================================
# 2. LOAD ENRICHED KNOWLEDGE GRAPH
# ============================================================

print("\n[2] Loading enriched knowledge graph...")

kg = Graph()

kg.parse(
    REFERENCE_KG,
    format="nt"
)

print("Reference KG triples:", len(kg))


# ============================================================
# 3. DIRECT FACT CHECKING
# ============================================================

def check_fact(s, p, o):

    triple = (
        URIRef(s),
        URIRef(p),
        URIRef(o)
    )

    if triple in kg:

        return 1.0

    return 0.0


def generate_predictions(facts):

    return np.asarray([
        check_fact(s, p, o)
        for _, s, p, o, label in facts
    ], dtype=np.float64)


print("\n[3] Generating predictions...")

train_probs = generate_predictions(
    train_facts
)

test_probs = generate_predictions(
    test_facts
)

y_train = np.asarray([
    label
    for _, s, p, o, label in train_facts
], dtype=int)

print(
    "Training exact matches:",
    int(train_probs.sum())
)

print(
    "Testing exact matches:",
    int(test_probs.sum())
)


# ============================================================
# 4. EVALUATE TRAINING PERFORMANCE
# ============================================================

print("\n[4] Evaluating training performance...")

train_predictions = (
    train_probs >= 0.5
).astype(int)

auc = roc_auc_score(
    y_train,
    train_probs
)

accuracy = accuracy_score(
    y_train,
    train_predictions
)

precision = precision_score(
    y_train,
    train_predictions,
    zero_division=0
)

recall = recall_score(
    y_train,
    train_predictions,
    zero_division=0
)

f1 = f1_score(
    y_train,
    train_predictions,
    zero_division=0
)

tn, fp, fn, tp = confusion_matrix(
    y_train,
    train_predictions,
    labels=[0, 1]
).ravel()

print(f"ROC-AUC:   {auc:.4f}")
print(f"Accuracy:  {accuracy:.4f}")
print(f"Precision: {precision:.4f}")
print(f"Recall:    {recall:.4f}")
print(f"F1-score:  {f1:.4f}")

print("\nConfusion matrix:")

print("True positives:", tp)
print("True negatives:", tn)
print("False positives:", fp)
print("False negatives:", fn)


# ============================================================
# 5. RELATION-SPECIFIC ANALYSIS
# ============================================================

print("\n[5] Relation-specific performance...")

relations = sorted({
    p for _, s, p, o, label in train_facts
})

for relation in relations:

    indices = [
        i
        for i, fact in enumerate(train_facts)
        if fact[2] == relation
    ]

    relation_labels = y_train[indices]
    relation_probs = train_probs[indices]

    relation_name = relation.rsplit("/", 1)[-1]

    positive_count = int(
        (relation_labels == 1).sum()
    )

    negative_count = int(
        (relation_labels == 0).sum()
    )

    true_matches = int(
        (
            (relation_labels == 1)
            & (relation_probs == 1)
        ).sum()
    )

    false_matches = int(
        (
            (relation_labels == 0)
            & (relation_probs == 1)
        ).sum()
    )

    print(f"\n{relation_name}")

    print(
        f"  True matches: "
        f"{true_matches}/{positive_count}"
    )

    print(
        f"  False matches: "
        f"{false_matches}/{negative_count}"
    )

    if len(np.unique(relation_labels)) == 2:

        relation_auc = roc_auc_score(
            relation_labels,
            relation_probs
        )

        print(f"  ROC-AUC: {relation_auc:.4f}")


# ============================================================
# 6. WRITE GERBIL RESULTS
# ============================================================

def write_results(path, facts, predictions):

    if len(facts) != len(predictions):

        raise ValueError(
            "Prediction count mismatch."
        )

    if not np.isfinite(predictions).all():

        raise ValueError(
            "Non-finite predictions."
        )

    with open(
        path,
        "w",
        encoding="utf-8"
    ) as file:

        for fact, score in zip(
            facts,
            predictions
        ):

            stmt = fact[0]

            file.write(
                f'<{stmt}> '
                f'<{TRUTH_VALUE}> '
                f'"{float(score)}"'
                f'^^<{XSD.double}> .\n'
            )

    result_graph = Graph()

    result_graph.parse(
        path,
        format="nt"
    )

    expected_iris = {
        URIRef(fact[0])
        for fact in facts
    }

    actual_iris = set(
        result_graph.subjects(
            predicate=TRUTH_VALUE
        )
    )

    assert len(result_graph) == len(facts)
    assert actual_iris == expected_iris

    for s, p, o in result_graph:

        assert p == TRUTH_VALUE
        assert o.datatype == XSD.double
        assert 0.0 <= float(o) <= 1.0

    print(
        f"Saved and validated: {path} "
        f"({len(result_graph)} predictions)"
    )


print("\n[6] Writing GERBIL results...")

write_results(
    TRAIN_RESULT,
    train_facts,
    train_probs
)

write_results(
    TEST_RESULT,
    test_facts,
    test_probs
)


# ============================================================
# FINAL SUMMARY
# ============================================================

print("\n" + "=" * 80)
print("FACT CHECKER V3.1 COMPLETED")
print("=" * 80)

print(f"Training ROC-AUC: {auc:.4f}")
print(f"Training accuracy: {accuracy:.4f}")

print("\nPrevious V2 OOF AUC: 0.5653")

print(
    f"Direct KG training AUC: {auc:.4f}"
)

print("\nTraining result:", TRAIN_RESULT)
print("Testing result:", TEST_RESULT)

print("\nNo internet requests were made.")
print("No embeddings were retrained.")
print("No machine learning models were trained.")

print("=" * 80)
