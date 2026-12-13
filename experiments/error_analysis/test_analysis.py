import unittest

from rdflib import Literal, URIRef

from evaluate_paths import Example, cross_validate, fit_rules, rank
from graph_evidence import DBO, Claim, GraphEvidence, Hop, Pattern, direction, eligible, path_triples

ROOT = "http://example.org/"
PREDICATE = DBO + "director"
FIRST = DBO + "producer"
SECOND = DBO + "starring"
REDIRECT = DBO + "wikiPageRedirects"
LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
PATTERN = Pattern(Hop(FIRST, True), Hop(SECOND, False))


class GraphEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.claim = Claim(ROOT + "claim", ROOT + "subject", PREDICATE, ROOT + "object", 1)
        self.graph = GraphEvidence({self.claim.subject, self.claim.object})

    def add(self, subject, predicate, object_):
        if not isinstance(object_, Literal):
            object_ = URIRef(object_)
        self.graph.triple(URIRef(subject), URIRef(predicate), object_)

    def test_exact_lookup_and_alternatives_preserve_direction(self):
        s, p, o = self.claim.subject, self.claim.predicate, self.claim.object
        alternative = ROOT + "other"
        self.add(o, p, s)
        self.add(s, p, alternative)
        self.assertFalse(self.graph.exact_match(self.claim))
        self.assertEqual(self.graph.alternative_objects(self.claim), [alternative])
        self.add(s, p, o)
        self.assertTrue(self.graph.exact_match(self.claim))
        self.assertEqual(self.graph.alternative_objects(self.claim), [alternative])

    def test_path_examples_reconstruct_observed_edges_in_all_directions(self):
        s, o = self.claim.subject, self.claim.object
        observed = set()
        for i, (first, second) in enumerate(((True, True), (True, False), (False, True), (False, False))):
            middle = ROOT + f"middle{i}"
            observed.add((s, FIRST, middle) if first else (middle, FIRST, s))
            observed.add((middle, SECOND, o) if second else (o, SECOND, middle))
        for triple in observed:
            self.add(*triple)
        paths = self.graph.two_hop_paths(self.claim)
        self.assertEqual({direction(pattern) for pattern in paths}, {">>", "><", "<>", "<<"})
        self.assertEqual(sum(evidence.count for evidence in paths.values()), 4)
        for pattern, evidence in paths.items():
            self.assertTrue(set(path_triples(self.claim, pattern, evidence.intermediate)) <= observed)

    def test_alias_diagnostic_does_not_change_exact_match(self):
        s, p, o = self.claim.subject, self.claim.predicate, self.claim.object
        alternative = ROOT + "redirect-target"
        self.add(s, REDIRECT, alternative)
        self.add(alternative, p, o)
        self.add(s, LABEL, Literal("Example"))
        self.assertEqual(self.graph.alias_counts[LABEL], 1)
        self.assertFalse(self.graph.exact_match(self.claim))
        self.assertEqual(self.graph.alias_substitutions(self.claim), [{
            "substituted": "subject", "link": (s, REDIRECT, alternative), "matched_triple": (alternative, p, o),
        }])
        self.assertFalse(eligible(Pattern(Hop(REDIRECT, True), Hop(p, True))))


def example(i, label, exact=False, pattern=False, predicate=PREDICATE):
    claim = Claim(ROOT + f"claim{i}", ROOT + f"subject{i}", predicate, ROOT + "object", label)
    return Example(claim, exact, frozenset({PATTERN}) if pattern else frozenset())


class PathEvaluationTest(unittest.TestCase):
    def test_single_positive_and_unused_predicates_do_not_supply_rules(self):
        self.assertFalse(fit_rules([example(1, 1, pattern=True), example(2, 0)]))
        rules = fit_rules([example(1, 1, pattern=True), example(2, 1, pattern=True), example(3, 0)])
        self.assertGreater(rank(example(4, 1, pattern=True), rules).score, 0)
        self.assertEqual(rank(example(5, 1, pattern=True, predicate=FIRST), rules).score, 0)
        self.assertEqual(rank(example(6, 1, exact=True, pattern=True), rules).score, 1)

    def test_outer_rules_use_only_fit_claims_and_each_claim_is_scored_once(self):
        examples = [
            example(i, int(i < 25), exact=i < 15, pattern=15 <= i < 25)
            for i in range(50)
        ]
        predictions, classes, folds = cross_validate(examples)
        seen = []
        for fold in folds:
            fit_ids = {examples[i].claim.statement_id for i in fold.fit}
            self.assertFalse(set(fold.fit) & set(fold.validation))
            self.assertEqual({examples[i].claim.label for i in fold.validation}, {0, 1})
            seen.extend(fold.validation)
            for rule in fold.rules:
                self.assertTrue(set(rule.positive_ids + rule.negative_ids) <= fit_ids)
        self.assertEqual(sorted(seen), list(range(len(examples))))
        self.assertTrue(all(predictions[i].score > 0 for i in range(15, 25)))
        self.assertGreater(sum(classes[:25]), 15)
        self.assertFalse(any(classes[25:]))


if __name__ == "__main__":
    unittest.main()
