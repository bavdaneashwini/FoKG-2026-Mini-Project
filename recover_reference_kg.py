
"""
Recover enriched reference KG from existing DBpedia cache.

No network requests.
No embedding retraining.
"""

import json
import os

from pathlib import Path
from collections import Counter

from rdflib import Graph, RDF, URIRef


# ============================================================
# CONFIGURATION
# ============================================================

ORIGINAL_KG = "datasets/reference-kg.nt"
ENRICHED_KG = "datasets/reference-kg-v3.nt"

TRAIN_FILE = "datasets/train-data-26.txt"
TEST_FILE = "datasets/test-data-26.txt"

CACHE_DIR = Path("datasets/dbpedia_cache")

TRUTH_VALUE = URIRef(
    "http://swc2017.aksw.org/hasTruthValue"
)

print("=" * 80)
print("RECOVER REFERENCE KNOWLEDGE GRAPH - V3")
print("=" * 80)


# ============================================================
# 1. LOAD TRAINING AND TESTING DATASETS
# ============================================================

def load_facts(path):

    graph = Graph()
    graph.parse(path, format="nt")

    facts = []

    for stmt in graph.subjects(RDF.type, RDF.Statement):

        s = graph.value(stmt, RDF.subject)
        p = graph.value(stmt, RDF.predicate)
        o = graph.value(stmt, RDF.object)

        truth = graph.value(stmt, TRUTH_VALUE)

        if s is None or p is None or o is None:
            raise ValueError(f"Incomplete statement: {stmt}")

        facts.append((
            str(s),
            str(p),
            str(o),
            float(truth) if truth is not None else None
        ))

    return facts


print("\n[1] Loading datasets...")

train_facts = load_facts(TRAIN_FILE)
test_facts = load_facts(TEST_FILE)

print("Training facts:", len(train_facts))
print("Testing facts:", len(test_facts))

target_entities = sorted({
    entity
    for s, p, o, label in train_facts + test_facts
    for entity in (s, o)
})

batches = [
    target_entities[i:i + 10]
    for i in range(0, len(target_entities), 10)
]


# ============================================================
# 2. RECOVER CACHED DBPEDIA TRIPLES
# ============================================================

print("\n[2] Recovering cached DBpedia triples...")

if not CACHE_DIR.exists():
    raise FileNotFoundError(CACHE_DIR)

downloaded_triples = set()

successful_batches = Counter()
missing_batches = []
invalid_batches = []

for batch_number, entities in enumerate(batches, start=1):

    for direction in ["outgoing", "incoming"]:

        cache_file = CACHE_DIR / (
            f"{direction}_{batch_number:04d}.json"
        )

        if not cache_file.exists():

            missing_batches.append(
                (batch_number, direction)
            )

            continue

        try:

            with open(cache_file, encoding="utf-8") as file:
                data = json.load(file)

            if (
                data.get("entities") != entities
                or data.get("direction") != direction
                or data.get("query_version") != 1
            ):
                raise ValueError("Cache metadata mismatch")

            batch_triples = set()

            for triple in data["triples"]:

                if (
                    len(triple) != 3
                    or not all(
                        isinstance(value, str)
                        for value in triple
                    )
                ):
                    raise ValueError("Invalid cached triple")

                batch_triples.add(tuple(triple))

            downloaded_triples.update(batch_triples)

            successful_batches[direction] += 1

        except (OSError, ValueError, KeyError, TypeError) as error:

            invalid_batches.append(
                (batch_number, direction)
            )

            print(f"Skipping {cache_file.name}: {error}")


print("Successful outgoing batches:",
      successful_batches["outgoing"])

print("Successful incoming batches:",
      successful_batches["incoming"])

print("Missing batches:", len(missing_batches))
print("Invalid batches:", len(invalid_batches))

print("Recovered unique triples:",
      len(downloaded_triples))

if not downloaded_triples:
    raise RuntimeError("No cached triples recovered.")

print("Missing batch details:", missing_batches)


# ============================================================
# 3. LOAD ORIGINAL REFERENCE KG
# ============================================================

print("\n[3] Loading original reference KG...")

graph = Graph()
graph.parse(ORIGINAL_KG, format="nt")

original_triples = {
    (str(s), str(p), str(o))
    for s, p, o in graph
    if isinstance(s, URIRef)
    and isinstance(o, URIRef)
}

del graph

print("Original triples:", len(original_triples))


# ============================================================
# 4. COVERAGE ANALYSIS
# ============================================================

def analyze_coverage(name, triples, facts):

    entities = set()
    relations = set()

    for s, p, o in triples:

        entities.add(s)
        entities.add(o)
        relations.add(p)

    fact_entities = {
        entity
        for s, p, o, label in facts
        for entity in (s, o)
    }

    fact_relations = {
        p for s, p, o, label in facts
    }

    covered_entities = fact_entities & entities
    covered_relations = fact_relations & relations

    fully_covered = sum(
        s in entities
        and p in relations
        and o in entities
        for s, p, o, label in facts
    )

    exact_matches = sum(
        (s, p, o) in triples
        for s, p, o, label in facts
    )

    print(f"\n{name}")

    print("KG entities:", len(entities))
    print("KG relations:", len(relations))

    print(
        f"Entity coverage: "
        f"{len(covered_entities)}/{len(fact_entities)} "
        f"({len(covered_entities) / len(fact_entities):.2%})"
    )

    print(
        f"Relation coverage: "
        f"{len(covered_relations)}/{len(fact_relations)}"
    )

    print(
        f"Complete fact coverage: "
        f"{fully_covered}/{len(facts)} "
        f"({fully_covered / len(facts):.2%})"
    )

    print("Exact triple matches:", exact_matches)

    print(
        "Missing relations:",
        sorted(fact_relations - relations)
    )


print("\n[4] Original KG coverage...")

analyze_coverage(
    "ORIGINAL KG - TRAIN",
    original_triples,
    train_facts
)

analyze_coverage(
    "ORIGINAL KG - TEST",
    original_triples,
    test_facts
)

original_label_matches = {}

for label in [0.0, 1.0]:

    original_label_matches[label] = sum(
        (s, p, o) in original_triples
        for s, p, o, truth in train_facts
        if truth == label
    )


# ============================================================
# 5. MERGE KNOWLEDGE GRAPHS
# ============================================================

print("\n[5] Merging knowledge graphs...")

original_count = len(original_triples)
downloaded_count = len(downloaded_triples)

# Update in place to reduce memory usage.

original_triples.update(downloaded_triples)

enriched_triples = original_triples

del downloaded_triples

new_count = len(enriched_triples) - original_count

print("Original triples:", original_count)
print("Recovered triples:", downloaded_count)
print("New unique triples:", new_count)
print("Enriched triples:", len(enriched_triples))


# ============================================================
# 6. WRITE ENRICHED REFERENCE KG
# ============================================================

print("\n[6] Writing enriched reference KG...")

temporary_file = ENRICHED_KG + ".tmp"

with open(
    temporary_file,
    "w",
    encoding="utf-8"
) as file:

    for s, p, o in enriched_triples:

        file.write(
            f"{URIRef(s).n3()} "
            f"{URIRef(p).n3()} "
            f"{URIRef(o).n3()} .\n"
        )

os.replace(temporary_file, ENRICHED_KG)

print("Saved:", ENRICHED_KG)

print(
    "File size:",
    round(
        os.path.getsize(ENRICHED_KG) / (1024 ** 2),
        2
    ),
    "MB"
)


# ============================================================
# 7. ENRICHED KG COVERAGE
# ============================================================

print("\n[7] Enriched KG coverage...")

analyze_coverage(
    "ENRICHED KG - TRAIN",
    enriched_triples,
    train_facts
)

analyze_coverage(
    "ENRICHED KG - TEST",
    enriched_triples,
    test_facts
)


# ============================================================
# 8. EXACT MATCH ANALYSIS
# ============================================================

print("\n[8] Training exact match analysis...")

for label in [0.0, 1.0]:

    facts = [
        (s, p, o)
        for s, p, o, truth in train_facts
        if truth == label
    ]

    enriched_matches = sum(
        fact in enriched_triples
        for fact in facts
    )

    print(f"\nTruth label: {label}")

    print(
        f"Original KG: "
        f"{original_label_matches[label]}/{len(facts)}"
    )

    print(
        f"Enriched KG: "
        f"{enriched_matches}/{len(facts)}"
    )


# ============================================================
# FINAL SUMMARY
# ============================================================

print("\n" + "=" * 80)
print("REFERENCE KG RECOVERY COMPLETED")
print("=" * 80)

print("Original triples:", original_count)
print("Recovered DBpedia triples:", downloaded_count)
print("New unique triples:", new_count)
print("Final KG triples:", len(enriched_triples))

print("Missing batches:", len(missing_batches))
print("Invalid batches:", len(invalid_batches))

print("\nOriginal KG preserved:", ORIGINAL_KG)
print("Enriched KG saved:", ENRICHED_KG)

print("\nNo internet requests were made.")
print("No embeddings were retrained.")

print("=" * 80)
