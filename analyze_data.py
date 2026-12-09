
from rdflib import Graph, RDF, URIRef
from collections import Counter

REFERENCE_FILE = "datasets/reference-kg.nt"
TRAIN_FILE = "datasets/train-data-26.txt"
TEST_FILE = "datasets/test-data-26.txt"

TRUTH_VALUE = URIRef(
    "http://swc2017.aksw.org/hasTruthValue"
)


def load_facts(path):
    graph = Graph()
    graph.parse(path, format="nt")

    facts = []

    for stmt in graph.subjects(RDF.type, RDF.Statement):
        s = graph.value(stmt, RDF.subject)
        p = graph.value(stmt, RDF.predicate)
        o = graph.value(stmt, RDF.object)
        label = graph.value(stmt, TRUTH_VALUE)

        if s is not None and p is not None and o is not None:
            facts.append((s, p, o, label))

    return facts


print("Loading training and testing datasets...")

train = load_facts(TRAIN_FILE)
test = load_facts(TEST_FILE)

print("Training facts:", len(train))
print("Testing facts:", len(test))

print("\nTraining label distribution:")
print(Counter(float(f[3]) for f in train if f[3] is not None))

print("\nLoading reference knowledge graph...")

kg = Graph()
kg.parse(REFERENCE_FILE, format="nt")

entities = set()
relations = set()
triples = set()

for s, p, o in kg:
    if isinstance(s, URIRef) and isinstance(o, URIRef):
        entities.update([s, o])
        relations.add(p)
        triples.add((s, p, o))

print("\nREFERENCE KG STATISTICS")
print("RDF triples:", len(kg))
print("URI-only triples:", len(triples))
print("Entities:", len(entities))
print("Relations:", len(relations))


def analyze_coverage(name, facts):
    dataset_entities = {
        entity
        for s, p, o, label in facts
        for entity in (s, o)
    }

    dataset_relations = {p for s, p, o, label in facts}

    covered_entities = dataset_entities & entities
    covered_relations = dataset_relations & relations

    fully_covered = sum(
        s in entities and p in relations and o in entities
        for s, p, o, label in facts
    )

    exact_matches = sum(
        (s, p, o) in triples
        for s, p, o, label in facts
    )

    print(f"\n{name} COVERAGE")
    print("Unique entities:", len(dataset_entities))
    print("Covered entities:", len(covered_entities))
    print(
        f"Entity coverage: "
        f"{len(covered_entities) / len(dataset_entities):.2%}"
    )
    print("Unique relations:", len(dataset_relations))
    print("Covered relations:", len(covered_relations))
    print("Fully covered facts:", fully_covered)
    print(f"Fact coverage: {fully_covered / len(facts):.2%}")
    print("Exact triple matches:", exact_matches)


analyze_coverage("TRAINING", train)
analyze_coverage("TESTING", test)

print("\nAnalysis complete.")

print("\nMISSING RELATIONS")

dataset_relations = {
    p for s, p, o, label in train + test
}

for relation in sorted(dataset_relations - relations):
    print(relation)


print("\nTRAINING EXACT MATCH ANALYSIS")

for label in [0.0, 1.0]:
    facts = [
        (s, p, o)
        for s, p, o, truth in train
        if truth is not None and float(truth) == label
    ]

    matches = sum(
        triple in triples for triple in facts
    )

    print(
        f"Label {label}: "
        f"{matches}/{len(facts)} exact matches"
    )


print("\nREFERENCE KG SAMPLE")

for i, (s, p, o) in enumerate(kg):
    if i == 5:
        break

    print(s, p, o)
