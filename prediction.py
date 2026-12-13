"""Exact membership and bounded redirect evidence against a loaded RDF graph."""

from collections import defaultdict, deque
from dataclasses import dataclass
from urllib.parse import urlsplit

from rdflib import Graph, URIRef

REDIRECT = URIRef("http://dbpedia.org/ontology/wikiPageRedirects")
TERMS = ("subject", "predicate", "object")
DEFAULT_STRATEGY = "either"
STRATEGIES = {
    "exact": "Exact lookup",
    "forward": "Single forward redirect",
    "either": "Single redirect in either direction",
    "bounded": "Bounded redirects on either endpoint",
}

# One extra step covers short redirect chains. Both bounds limit drift and query cost.
MAX_DEPTH = 2
MAX_TRAILS = 48
Triple = tuple[URIRef, URIRef, URIRef]


def validate_triple(subject, predicate, object_) -> Triple:
    terms = []
    for key, value in zip(TERMS, (subject, predicate, object_)):
        if not isinstance(value, str):
            raise ValueError(f"{key} must be a URI")
        value = value.strip()
        try:
            parts = urlsplit(value)
            valid = parts.scheme in {"http", "https"} and bool(parts.hostname)
        except ValueError:
            valid = False
        if not valid or any(char.isspace() or ord(char) < 32 or char in '<>"{}|\\^`' for char in value):
            raise ValueError(f"{key} must be a valid HTTP(S) URI")
        terms.append(URIRef(value))
    return tuple(terms)


@dataclass(frozen=True)
class Step:
    source: URIRef
    destination: URIRef
    forward: bool

    def as_dict(self):
        return {
            "source": self.source, "destination": self.destination,
            "direction": "forward" if self.forward else "reverse",
            "triple": (self.source, REDIRECT, self.destination),
        }


Trail = tuple[Step, ...]


@dataclass
class Walk:
    trails: dict[URIRef, list[Trail]]
    cycle: bool
    truncated: bool


@dataclass(frozen=True)
class Evidence:
    triple: Triple
    subject_steps: Trail
    object_steps: Trail
    branching: bool

    @property
    def single_step(self):
        return len(self.subject_steps) + len(self.object_steps) == 1

    def as_dict(self):
        return {
            "matching_triple": self.triple,
            "substitution": "both" if self.subject_steps and self.object_steps else "subject" if self.subject_steps else "object",
            "subject_steps": [step.as_dict() for step in self.subject_steps],
            "object_steps": [step.as_dict() for step in self.object_steps],
            "branching": self.branching,
        }


@dataclass
class Prediction:
    original: Triple
    exact: bool
    status: str
    scores: dict[str, int]
    evidence: tuple[Evidence, ...] = ()
    cycle: bool = False
    truncated: bool = False
    ambiguous: bool = False

    def evidence_for(self, strategy):
        if strategy == "exact":
            return ()
        if strategy == "bounded":
            return self.evidence
        single = tuple(item for item in self.evidence if item.single_step)
        if strategy == "forward":
            return tuple(item for item in single if (item.subject_steps or item.object_steps)[0].forward)
        return single

    def as_dict(self, strategy=DEFAULT_STRATEGY):
        evidence = self.evidence_for(strategy)
        truncated = strategy != "exact" and self.truncated
        ambiguous = not self.scores[strategy] and (bool(evidence) or truncated)
        status = "insufficient_evidence"
        if self.exact:
            status = "exact_match"
        elif self.scores[strategy]:
            status = "redirect_evidence"
        elif ambiguous:
            status = "ambiguous_evidence"
        return {
            "original_triple": self.original, "status": status, "scores": self.scores,
            "evidence": [item.as_dict() for item in evidence],
            "cycle": strategy != "exact" and self.cycle, "truncated": truncated, "ambiguous": ambiguous,
        }


class FactChecker:
    def __init__(self, graph: Graph):
        self.graph = graph
        forward, reverse = defaultdict(set), defaultdict(set)
        for source, destination in graph.subject_objects(REDIRECT):
            if isinstance(source, URIRef) and isinstance(destination, URIRef):
                forward[source].add(destination)
                reverse[destination].add(source)
        self.forward = {node: tuple(sorted(neighbors)) for node, neighbors in forward.items()}
        self.reverse = {node: tuple(sorted(neighbors)) for node, neighbors in reverse.items()}

    def _walk(self, root: URIRef, forward: bool) -> Walk:
        adjacency = self.forward if forward else self.reverse
        trails = defaultdict(list)
        queue = deque([(root, (root,), ())])
        seen_steps = 0
        cycle = False
        while queue:
            node, visited, trail = queue.popleft()
            for neighbor in adjacency.get(node, ()):
                if neighbor in visited:
                    cycle = True
                    continue
                if seen_steps >= MAX_TRAILS:
                    return Walk(trails, cycle, True)
                step = Step(node, neighbor, True) if forward else Step(neighbor, node, False)
                extended = trail + (step,)
                trails[neighbor].append(extended)
                seen_steps += 1
                if len(extended) < MAX_DEPTH:
                    queue.append((neighbor, visited + (neighbor,), extended))
        return Walk(trails, cycle, False)

    def _options(self, root):
        forward = self._walk(root, True)
        reverse = self._walk(root, False)
        options = defaultdict(list, {root: [()]})
        for walk in (forward, reverse):
            for node, trails in walk.trails.items():
                options[node].extend(trails)
        return options, forward, reverse

    def _evidence(self, subjects, predicate, objects):
        evidence = []
        for subject, first_trails in subjects.items():
            for object_, second_trails in objects.items():
                triple = (subject, predicate, object_)
                if triple not in self.graph:
                    continue
                for first in first_trails:
                    for second in second_trails:
                        branching = any(len(self.forward.get(step.source, ())) > 1 for step in first + second)
                        evidence.append(Evidence(triple, first, second, branching))
        return tuple(sorted(set(evidence), key=lambda item: (
            item.triple, tuple((s.source, s.destination, s.forward) for s in item.subject_steps),
            tuple((s.source, s.destination, s.forward) for s in item.object_steps),
        )))

    def predict(self, subject, predicate, object_, *, redirects=True) -> Prediction:
        original = validate_triple(subject, predicate, object_)
        if original in self.graph:
            return Prediction(original, True, "exact_match", dict.fromkeys(STRATEGIES, 1))
        scores = dict.fromkeys(STRATEGIES, 0)
        if not redirects:
            return Prediction(original, False, "insufficient_evidence", scores)

        subject, predicate, object_ = original
        subjects, sf, sr = self._options(subject)
        objects, of, orev = self._options(object_)
        evidence = self._evidence(subjects, predicate, objects)
        cycle = any(walk.cycle for walk in (sf, sr, of, orev))
        truncated = any(walk.truncated for walk in (sf, sr, of, orev))
        matching = {item.triple for item in evidence}
        ambiguous = len(matching) > 1 or any(item.branching for item in evidence) or truncated

        single = [item for item in evidence if item.single_step]
        forward = [item for item in single if (item.subject_steps + item.object_steps)[0].forward]
        if not (sf.truncated or of.truncated or sf.cycle or of.cycle):
            scores["forward"] = int(len({item.triple for item in forward}) == 1 and not any(item.branching for item in forward))
        if not truncated:
            scores["either"] = int(len({item.triple for item in single}) == 1 and not any(item.branching for item in single))
            scores["bounded"] = int(bool(evidence) and not ambiguous)

        if ambiguous:
            status = "ambiguous_evidence"
        elif evidence:
            status = "redirect_evidence"
        else:
            status = "insufficient_evidence"
        return Prediction(original, False, status, scores, evidence, cycle, truncated, ambiguous)

    def alternative_objects(self, triple: Triple, limit=8):
        subject, predicate, object_ = triple
        return sorted({term for term in self.graph.objects(subject, predicate) if term != object_}, key=str)[:limit]
