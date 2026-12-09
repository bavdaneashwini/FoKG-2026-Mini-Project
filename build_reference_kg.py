
"""
Reference Knowledge Graph Builder - FoKG 2026

V3: Enrich the existing reference knowledge graph
using relevant background triples from DBpedia.

Use only if external DBpedia data is permitted
under the course rules.
"""

import os
import time
import json
from pathlib import Path
from collections import Counter

import requests

from rdflib import Graph, RDF, URIRef


# ============================================================
# CONFIGURATION
# ============================================================

TRAIN_FILE = "datasets/train-data-26.txt"
TEST_FILE = "datasets/test-data-26.txt"

ORIGINAL_KG = "datasets/reference-kg.nt"
ENRICHED_KG = "datasets/reference-kg-v3.nt"

CACHE_DIR = Path("datasets/dbpedia_cache")

ENDPOINT = "https://dbpedia.org/sparql"

TRUTH_VALUE = URIRef(
    "http://swc2017.aksw.org/hasTruthValue"
)

BATCH_SIZE = 10
PAGE_SIZE = 2000
MAX_RETRIES = 4
REQUEST_DELAY = 1.5
TIMEOUT = 90

CACHE_DIR.mkdir(parents=True, exist_ok=True)

session = requests.Session()

session.headers.update({
    "Accept": "application/sparql-results+json",
    "User-Agent": "FoKG2026-Student-FactChecker/1.0"
})

print("=" * 80)
print("REFERENCE KNOWLEDGE GRAPH BUILDER - V3")
print("=" * 80)


# ============================================================
# 1. LOAD DATASETS
# ============================================================

def load_facts(path):

    graph = Graph()
    graph.parse(path, format="nt")

    facts = []

    for stmt in graph.subjects(RDF.type, RDF.Statement):

        s = graph.value(stmt, RDF.subject)
        p = graph.value(stmt, RDF.predicate)
        o = graph.value(stmt, RDF.object)

        label = graph.value(stmt, TRUTH_VALUE)

        if s is None or p is None or o is None:
            raise ValueError(f"Incomplete statement: {stmt}")

        facts.append((
            str(s),
            str(p),
            str(o),
            float(label) if label is not None else None
        ))

    return facts


print("\n[1] Loading datasets...")

train_facts = load_facts(TRAIN_FILE)
test_facts = load_facts(TEST_FILE)

all_facts = train_facts + test_facts

target_entities = sorted({
    entity
    for s, p, o, label in all_facts
    for entity in (s, o)
})

target_relations = sorted({
    p for s, p, o, label in all_facts
})

print("Training facts:", len(train_facts))
print("Testing facts:", len(test_facts))
print("Target entities:", len(target_entities))
print("Target relations:", len(target_relations))


# ============================================================
# 2. SPARQL REQUEST FUNCTION
# ============================================================

def execute_query(query):

    for attempt in range(1, MAX_RETRIES + 1):

        try:

            response = session.get(
                ENDPOINT,
                params={
                    "query": query,
                    "format": "application/sparql-results+json"
                },
                timeout=TIMEOUT
            )

            response.raise_for_status()

            # Virtuoso may return partial results when
            # a server-side query limit is reached.

            if response.headers.get("X-SQL-State"):
                raise RuntimeError(
                    "Endpoint reported a query execution limit."
                )

            data = response.json()

            time.sleep(REQUEST_DELAY)

            return data["results"]["bindings"]

        except (
            requests.RequestException,
            ValueError,
            KeyError,
            RuntimeError
        ) as error:

            print(
                f"  Request attempt "
                f"{attempt}/{MAX_RETRIES} failed: {error}"
            )

            if attempt < MAX_RETRIES:

                wait_time = 5 * (2 ** (attempt - 1))

                print(f"  Retrying in {wait_time} seconds...")

                time.sleep(wait_time)

    raise RuntimeError(
        "DBpedia request failed after maximum retries."
    )


# ============================================================
# 3. BUILD SPARQL QUERIES
# ============================================================

def build_query(entities, direction, offset):

    values = " ".join(
        URIRef(entity).n3()
        for entity in entities
    )

    if direction == "outgoing":

        pattern = """
            VALUES ?s { ENTITY_VALUES }
            ?s ?p ?o .
        """.replace("ENTITY_VALUES", values)

    elif direction == "incoming":

        pattern = """
            VALUES ?o { ENTITY_VALUES }
            ?s ?p ?o .
        """.replace("ENTITY_VALUES", values)

    else:

        raise ValueError("Invalid direction.")

    query = """
        SELECT DISTINCT ?s ?p ?o
        WHERE {
            TRIPLE_PATTERN

            FILTER(isIRI(?s) && isIRI(?o))

            FILTER(
                STRSTARTS(
                    STR(?p),
                    "http://dbpedia.org/ontology/"
                )
                ||
                ?p = <http://www.w3.org/1999/02/22-rdf-syntax-ns#type>
            )
        }
        ORDER BY ?s ?p ?o
        LIMIT PAGE_SIZE_VALUE
        OFFSET OFFSET_VALUE
    """

    query = query.replace(
        "TRIPLE_PATTERN",
        pattern
    )

    query = query.replace(
        "PAGE_SIZE_VALUE",
        str(PAGE_SIZE)
    )

    query = query.replace(
        "OFFSET_VALUE",
        str(offset)
    )

    return query


# ============================================================
# 4. RETRIEVE AND CACHE TRIPLES
# ============================================================

def fetch_batch(entities, direction, batch_number):

    cache_file = CACHE_DIR / (
        f"{direction}_{batch_number:04d}.json"
    )

    if cache_file.exists():

        with open(cache_file, encoding="utf-8") as file:

            cached = json.load(file)

        if (
            cached.get("entities") == entities
            and cached.get("direction") == direction
            and cached.get("query_version") == 1
        ):

            return {
                tuple(triple)
                for triple in cached["triples"]
            }

    triples = set()
    offset = 0

    while True:

        query = build_query(
            entities,
            direction,
            offset
        )

        bindings = execute_query(query)

        for binding in bindings:

            if not all(
                binding[key]["type"] == "uri"
                for key in ("s", "p", "o")
            ):
                continue

            triples.add((
                binding["s"]["value"],
                binding["p"]["value"],
                binding["o"]["value"]
            ))

        if len(bindings) < PAGE_SIZE:
            break

        offset += PAGE_SIZE

    temporary_file = cache_file.with_suffix(".tmp")

    with open(
        temporary_file,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump({
            "entities": entities,
            "direction": direction,
            "query_version": 1,
            "triples": sorted(triples)
        }, file)

    os.replace(temporary_file, cache_file)

    return triples


# ============================================================
# 5. DOWNLOAD RELEVANT BACKGROUND KNOWLEDGE
# ============================================================

print("\n[2] Retrieving relevant DBpedia triples...")

batches = [
    target_entities[i:i + BATCH_SIZE]
    for i in range(
        0,
        len(target_entities),
        BATCH_SIZE
    )
]

downloaded_triples = set()
failed_batches = []

print("Total batches:", len(batches))

for batch_number, entities in enumerate(
    batches,
    start=1
):

    print(
        f"\nBatch {batch_number}/{len(batches)} "
        f"({len(entities)} entities)"
    )

    for direction in ["outgoing", "incoming"]:

        try:

            triples = fetch_batch(
                entities,
                direction,
                batch_number
            )

            downloaded_triples.update(triples)

            print(
                f"  {direction}: "
                f"{len(triples)} triples"
            )

        except RuntimeError as error:

            failed_batches.append(
                (batch_number, direction)
            )

            print(f"  Failed: {error}")

    print(
        "Total unique downloaded triples:",
        len(downloaded_triples)
    )


print("\nDownload summary:")

print(
    "Unique DBpedia triples:",
    len(downloaded_triples)
)

print("Failed batches:", len(failed_batches))

if failed_batches:

    print("Failed batch details:", failed_batches)

    raise RuntimeError(
        "Some batches failed. Run the script again "
        "to resume using the cached successful batches."
    )


# ============================================================
# 6. LOAD ORIGINAL REFERENCE KG
# ============================================================

print("\n[3] Loading original reference KG...")

original_graph = Graph()

original_graph.parse(
    ORIGINAL_KG,
    format="nt"
)

original_triples = {
    (str(s), str(p), str(o))
    for s, p, o in original_graph
    if isinstance(s, URIRef)
    and isinstance(o, URIRef)
}

del original_graph

print(
    "Original reference triples:",
    len(original_triples)
)


# ============================================================
# 7. MERGE KNOWLEDGE GRAPHS
# ============================================================

print("\n[4] Merging reference knowledge graphs...")

new_triples = (
    downloaded_triples - original_triples
)

enriched_triples = (
    original_triples | downloaded_triples
)

print("New unique triples:", len(new_triples))

print(
    "Enriched KG triples:",
    len(enriched_triples)
)


# ============================================================
# 8. WRITE ENRICHED REFERENCE KG
# ============================================================

print("\n[5] Writing enriched reference KG...")

temporary_kg = ENRICHED_KG + ".tmp"

with open(
    temporary_kg,
    "w",
    encoding="utf-8"
) as file:

    for s, p, o in sorted(enriched_triples):

        file.write(
            f"{URIRef(s).n3()} "
            f"{URIRef(p).n3()} "
            f"{URIRef(o).n3()} .\n"
        )

os.replace(temporary_kg, ENRICHED_KG)

print("Saved:", ENRICHED_KG)

print(
    "File size:",
    round(
        os.path.getsize(ENRICHED_KG)
        / (1024 ** 2),
        2
    ),
    "MB"
)


# ============================================================
# 9. COVERAGE ANALYSIS
# ============================================================

def analyze_coverage(name, triples, facts):

    entities = {
        entity
        for s, p, o in triples
        for entity in (s, o)
    }

    relations = {
        p for s, p, o in triples
    }

    fact_entities = {
        entity
        for s, p, o, label in facts
        for entity in (s, o)
    }

    fact_relations = {
        p for s, p, o, label in facts
    }

    covered_entities = (
        fact_entities & entities
    )

    covered_relations = (
        fact_relations & relations
    )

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

    print("Total KG entities:", len(entities))
    print("Total KG relations:", len(relations))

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


print("\n[6] Comparing knowledge graph coverage...")

analyze_coverage(
    "ORIGINAL KG - TRAIN",
    original_triples,
    train_facts
)

analyze_coverage(
    "ENRICHED KG - TRAIN",
    enriched_triples,
    train_facts
)

analyze_coverage(
    "ORIGINAL KG - TEST",
    original_triples,
    test_facts
)

analyze_coverage(
    "ENRICHED KG - TEST",
    enriched_triples,
    test_facts
)


# ============================================================
# 10. TRAINING EXACT MATCH ANALYSIS
# ============================================================

print("\n[7] Training exact match analysis...")

for label in [0.0, 1.0]:

    facts = [
        (s, p, o)
        for s, p, o, truth in train_facts
        if truth == label
    ]

    original_matches = sum(
        fact in original_triples
        for fact in facts
    )

    enriched_matches = sum(
        fact in enriched_triples
        for fact in facts
    )

    print(f"\nTruth label: {label}")

    print(
        f"Original KG: "
        f"{original_matches}/{len(facts)}"
    )

    print(
        f"Enriched KG: "
        f"{enriched_matches}/{len(facts)}"
    )


# ============================================================
# FINAL SUMMARY
# ============================================================

print("\n" + "=" * 80)
print("REFERENCE KG ENRICHMENT COMPLETED")
print("=" * 80)

print("Original triples:", len(original_triples))
print("Downloaded triples:", len(downloaded_triples))
print("New unique triples:", len(new_triples))
print("Final KG triples:", len(enriched_triples))

print("\nOriginal KG preserved:", ORIGINAL_KG)
print("Enriched KG saved:", ENRICHED_KG)
print("Download cache:", CACHE_DIR)

print("=" * 80)
