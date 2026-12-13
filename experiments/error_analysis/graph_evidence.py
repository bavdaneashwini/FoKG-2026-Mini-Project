"""Read benchmark claims and index the local RDF evidence around their endpoints."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from rdflib import Graph, RDF, URIRef
from rdflib.plugins.parsers.ntriples import W3CNTriplesParser

DBO = "http://dbpedia.org/ontology/"
TRUTH_VALUE = URIRef("http://swc2017.aksw.org/hasTruthValue")
EQUIVALENCE_LINKS = {
    "http://www.w3.org/2002/07/owl#sameAs",
    DBO + "wikiPageRedirects",
    "http://www.w3.org/2004/02/skos/core#exactMatch",
}
NAME_PROPERTIES = {
    "http://www.w3.org/2000/01/rdf-schema#label",
    "http://www.w3.org/2004/02/skos/core#altLabel",
    "http://xmlns.com/foaf/0.1/name",
}
ALIAS_PROPERTIES = EQUIVALENCE_LINKS | NAME_PROPERTIES
Triple = tuple[str, str, str]


@dataclass(frozen=True)
class Claim:
    statement_id: str
    subject: str
    predicate: str
    object: str
    label: int


class Hop(NamedTuple):
    predicate: str
    forward: bool


class Pattern(NamedTuple):
    first: Hop
    second: Hop


class PathEvidence(NamedTuple):
    count: int
    intermediate: str


def load_claims(path: Path) -> list[Claim]:
    graph = Graph().parse(path, format="nt")
    claims = []
    seen = set()
    for statement in sorted(graph.subjects(RDF.type, RDF.Statement, unique=True), key=str):
        terms = tuple(graph.value(statement, part, any=False) for part in (RDF.subject, RDF.predicate, RDF.object))
        label = graph.value(statement, TRUTH_VALUE, any=False)
        if not isinstance(statement, URIRef) or not all(isinstance(term, URIRef) for term in terms):
            raise ValueError(f"Expected a statement URI and three RDF identifiers for {statement}")
        if label is None or float(label) not in (0.0, 1.0):
            raise ValueError(f"Expected a supplied binary label for {statement}")
        if terms in seen:
            raise ValueError(f"Duplicate candidate triple at {statement}. Deduplicate it before cross-validation.")
        seen.add(terms)
        claims.append(Claim(str(statement), *map(str, terms), int(float(label))))
    if not claims:
        raise ValueError(f"No labeled claims in {path}")
    return claims


def load_reference_scores(path: Path) -> dict[str, int]:
    graph = Graph().parse(path, format="nt")
    scores = {}
    for statement, score in graph.subject_objects(TRUTH_VALUE):
        if str(statement) in scores or float(score) not in (0.0, 1.0):
            raise ValueError(f"Expected one binary reference score for {statement}")
        scores[str(statement)] = int(float(score))
    return scores


@lru_cache(maxsize=2048)
def hop(predicate: str, forward: bool) -> Hop:
    return Hop(predicate, forward)


def edge_triple(source: str, edge: Hop, target: str) -> Triple:
    if edge.forward:
        return source, edge.predicate, target
    return target, edge.predicate, source


def path_triples(claim: Claim, pattern: Pattern, intermediate: str) -> list[Triple]:
    return [
        edge_triple(claim.subject, pattern.first, intermediate),
        edge_triple(intermediate, pattern.second, claim.object),
    ]


def direction(pattern: Pattern) -> str:
    return "".join(">" if edge.forward else "<" for edge in pattern)


def eligible(pattern: Pattern) -> bool:
    """Keep concrete DBpedia ontology relations. Site links and aliases are diagnostics."""
    return all(
        edge.predicate.startswith(DBO)
        and not edge.predicate.startswith(DBO + "wikiPage")
        for edge in pattern
    )


class GraphEvidence:
    """Stream RDF with RDFLib, retaining edges touching the claims' endpoints."""

    def __init__(self, targets: set[str]):
        self.targets = targets
        self.edges: dict[str, set[tuple[str, Hop]]] = defaultdict(set)
        self.entities: set[str] = set()
        self.predicates: set[str] = set()
        self.alias_counts: Counter = Counter()
        self.alias_counts_touching_targets: Counter = Counter()
        self.alias_records: dict[str, set[Triple]] = defaultdict(set)
        self.triple_count = 0

    @classmethod
    def read(cls, path: Path, targets: set[str]) -> "GraphEvidence":
        index = cls(targets)
        with path.open("rb") as source:
            W3CNTriplesParser(index).parse(source)
        return index

    def triple(self, subject, predicate, object_):
        self.triple_count += 1
        s, p, o = map(str, (subject, predicate, object_))
        self.predicates.add(p)
        s_target = s in self.targets and isinstance(subject, URIRef)
        o_target = o in self.targets and isinstance(object_, URIRef)
        if s_target:
            self.entities.add(s)
        if o_target:
            self.entities.add(o)
        if p in ALIAS_PROPERTIES:
            self.alias_counts[p] += 1
            if s_target or o_target:
                self.alias_counts_touching_targets[p] += 1
            if p in NAME_PROPERTIES and s_target:
                self.alias_records[s].add((s, p, object_.n3()))
        if not isinstance(subject, URIRef) or not isinstance(object_, URIRef):
            return
        if s_target:
            self.edges[s].add((o, hop(p, True)))
        if o_target:
            self.edges[o].add((s, hop(p, False)))

    def exact_match(self, claim: Claim) -> bool:
        return (claim.object, hop(claim.predicate, True)) in self.edges.get(claim.subject, ())

    def alternative_objects(self, claim: Claim) -> list[str]:
        target_hop = hop(claim.predicate, True)
        return sorted(
            neighbor for neighbor, edge in self.edges.get(claim.subject, ())
            if edge == target_hop and neighbor != claim.object
        )

    def two_hop_paths(self, claim: Claim) -> dict[Pattern, PathEvidence]:
        """Join endpoint edges through one distinct intermediate, in all four directions."""
        object_edges = defaultdict(list)
        for neighbor, edge in self.edges.get(claim.object, ()):
            object_edges[neighbor].append(hop(edge.predicate, not edge.forward))

        paths = {}
        for intermediate, first in self.edges.get(claim.subject, ()):
            if intermediate in (claim.subject, claim.object):
                continue
            for second in object_edges.get(intermediate, ()):
                pattern = Pattern(first, second)
                previous = paths.get(pattern)
                if previous is None:
                    paths[pattern] = PathEvidence(1, intermediate)
                else:
                    paths[pattern] = PathEvidence(previous.count + 1, min(previous.intermediate, intermediate))
        return paths

    def alias_links(self, entity: str) -> list[tuple[str, Triple]]:
        return sorted(
            (neighbor, edge_triple(entity, edge, neighbor))
            for neighbor, edge in self.edges.get(entity, ())
            if edge.predicate in EQUIVALENCE_LINKS and neighbor != entity
        )

    def alias_substitutions(self, claim: Claim) -> list[dict]:
        """Find observed exact matches for one substituted endpoint, for review only."""
        matches = []
        for alias, link in self.alias_links(claim.subject):
            if (alias, hop(claim.predicate, False)) in self.edges.get(claim.object, ()):
                matches.append({"substituted": "subject", "link": link, "matched_triple": (alias, claim.predicate, claim.object)})
        for alias, link in self.alias_links(claim.object):
            if (alias, hop(claim.predicate, True)) in self.edges.get(claim.subject, ()):
                matches.append({"substituted": "object", "link": link, "matched_triple": (claim.subject, claim.predicate, alias)})
        return matches
