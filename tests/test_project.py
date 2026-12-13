import csv
from hashlib import sha256
import io
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from rdflib import Graph, URIRef

import app as web
import evaluation_reports
import factCheck as batch
from evaluation_metrics import evaluate
from factCheck import BASELINE_DIR, Claim, ROOT, SUBMISSION_DIR, read_predictions, score_claims, write_predictions
from prediction import DEFAULT_STRATEGY, FactChecker, REDIRECT


def uri(name):
    return URIRef("https://example.org/" + name)


S, P, O = map(uri, ("s", "p", "o"))
S2, O2, S3, O3 = map(uri, ("s2", "o2", "s3", "o3"))


def engine(*triples):
    g = Graph()
    for triple in triples:
        g.add(triple)
    return FactChecker(g)


class PredictionTests(unittest.TestCase):
    def test_exact_missing_and_reversed(self):
        checker = engine((S, P, O), (S, REDIRECT, S2), (S2, P, O))
        exact = checker.predict(S, P, O)
        self.assertEqual(exact.status, "exact_match")
        self.assertEqual(set(exact.scores.values()), {1})
        self.assertEqual(exact.evidence, ())
        for triple in ((S, P, O2), (O, P, S)):
            self.assertEqual(checker.predict(*triple).status, "insufficient_evidence")

    def test_invalid_identifiers(self):
        for bad in (None, 42, "not a URI", "https:///path", "https://[broken", "https://a.org/a b"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                engine().predict(bad, P, O)

    def test_forward_subject_redirect(self):
        pred = engine((S, REDIRECT, S2), (S2, P, O)).predict(S, P, O)
        self.assertEqual(pred.status, "redirect_evidence")
        self.assertEqual(pred.scores, {"exact": 0, "forward": 1, "either": 1, "bounded": 1})
        proof = pred.evidence[0].as_dict()
        self.assertEqual(proof["substitution"], "subject")
        self.assertEqual(proof["subject_steps"][0]["triple"], (S, REDIRECT, S2))
        self.assertEqual(proof["subject_steps"][0]["direction"], "forward")
        self.assertEqual(proof["matching_triple"], (S2, P, O))

    def test_reverse_object_redirect(self):
        pred = engine((O2, REDIRECT, O), (S, P, O2)).predict(S, P, O)
        self.assertEqual((pred.scores["forward"], pred.scores["either"]), (0, 1))
        proof = pred.evidence[0].as_dict()
        self.assertEqual(proof["substitution"], "object")
        self.assertEqual(proof["object_steps"][0]["direction"], "reverse")
        self.assertEqual(proof["object_steps"][0]["triple"], (O2, REDIRECT, O))

    def test_substitute_both_endpoints(self):
        pred = engine((S, REDIRECT, S2), (O2, REDIRECT, O), (S2, P, O2)).predict(S, P, O)
        self.assertEqual(pred.scores, {"exact": 0, "forward": 0, "either": 0, "bounded": 1})
        self.assertEqual(pred.evidence[0].as_dict()["substitution"], "both")

    def test_two_steps_allowed_three_are_outside_scope(self):
        head = ((S, REDIRECT, S2), (S2, REDIRECT, S3))
        self.assertEqual(engine(*head, (S3, P, O)).predict(S, P, O).scores["bounded"], 1)
        out_of_scope = engine(*head, (S3, REDIRECT, O3), (O3, P, O))
        self.assertFalse(out_of_scope.predict(S, P, O).evidence)

    def test_cycles_and_duplicate_triples(self):
        checker = engine((S, REDIRECT, S2), (S2, REDIRECT, S), (S2, P, O), (S2, P, O))
        pred = checker.predict(S, P, O)
        self.assertTrue(pred.cycle)
        self.assertEqual(pred.scores["forward"], 0)
        self.assertEqual({proof.triple for proof in pred.evidence}, {(S2, P, O)})
        self.assertEqual(len(pred.evidence), len(set(pred.evidence)))

    def test_ambiguous_and_truncated_redirects(self):
        checker = engine((S, REDIRECT, S2), (S, REDIRECT, S3), (S2, P, O), (S3, P, O))
        pred = checker.predict(S, P, O)
        self.assertEqual(pred.status, "ambiguous_evidence")
        self.assertEqual(set(pred.scores.values()), {0})
        checker = engine(*[(uri(f"alias{i}"), REDIRECT, S) for i in range(60)], (uri("alias0"), P, O))
        pred = checker.predict(S, P, O)
        self.assertTrue(pred.truncated and pred.ambiguous)
        self.assertEqual(pred.scores["bounded"], 0)

    def test_preserve_predicate_and_find_alternative_objects(self):
        checker = engine((S, REDIRECT, S2), (S2, uri("other"), O), (S, P, O2))
        self.assertEqual(checker.predict(S, P, O).status, "insufficient_evidence")
        self.assertEqual(checker.alternative_objects((S, P, O)), [O2])


class BatchTests(unittest.TestCase):
    def test_metrics_and_undefined_denominators(self):
        result = evaluate([0, 0, 1, 1], [0, 1, 0, 1], baseline=[0, 0, 0, 1])
        self.assertEqual(result["confusion_matrix"], [[1, 1], [1, 1]])
        self.assertEqual((result["f1"], result["roc_auc"], result["introduced_errors"]), (0.5, 0.5, 1))
        self.assertEqual(evaluate([0, 1], iter([0, 1]))["roc_auc"], 1.0)
        with self.assertRaises(ValueError):
            evaluate([None], [0])
        undefined = evaluate([0], [0])
        self.assertTrue(all(undefined[key] is None for key in ("precision", "recall", "f1", "roc_auc")))

    def test_gerbil_round_trip_and_separate_split_ids(self):
        first = Claim(uri("same-id"), (S, P, O), 1)
        second = Claim(uri("same-id"), (S, P, O2), None)
        output = ROOT / f"test-run-{uuid4().hex}"
        output.mkdir()
        train, test = output / "train.ttl", output / "test.ttl"
        try:
            write_predictions(train, [first], [1])
            write_predictions(test, [second], [0])
            self.assertEqual(read_predictions(train), {first.statement_id: 1.0})
            self.assertEqual(read_predictions(test), {second.statement_id: 0.0})
            self.assertIn(b"XMLSchema#double", train.read_bytes())
            with self.assertRaises(ValueError):
                write_predictions(train, [first, second], [1, 0])
        finally:
            train.unlink(missing_ok=True)
            test.unlink(missing_ok=True)
            output.rmdir()
        for directory in (BASELINE_DIR, SUBMISSION_DIR):
            with self.subTest(directory=directory.name), self.assertRaises(ValueError):
                write_predictions(directory / "result.ttl", [second], [0])

    def test_default_batch_reproduces_expected_split_bytes_and_guards_against_drift(self):
        graph = engine((O2, REDIRECT, O), (S, P, O2)).graph
        train = [Claim(uri("train"), (S, P, O), 1)]
        test = [Claim(uri("test"), (S, P, O), None)]
        expected = {name: batch.serialize_predictions(claims, [1])[1]
                    for name, claims in zip(batch.OUTPUT_NAMES, (train, test), strict=True)}
        hashes = {name: sha256(value).hexdigest() for name, value in expected.items()}
        folder = ROOT / f"test-run-{uuid4().hex}"
        folder.mkdir()
        self.addCleanup(folder.rmdir)
        graph_path = folder / "reference.nt"
        self.addCleanup(graph_path.unlink, missing_ok=True)
        graph.serialize(destination=graph_path, format="nt", encoding="utf-8")
        output = folder / "resultFile"
        output.mkdir()
        self.addCleanup(output.rmdir)
        for name in expected:
            self.addCleanup((output / name).unlink, missing_ok=True)
        with (patch.object(batch, "SUBMISSION_DIR", output),
              patch.object(batch, "load_claims", side_effect=[train, test] * 2),
              patch.object(batch, "REFERENCE_KG", graph_path),
              patch.object(batch, "submission_hashes", side_effect=[
                  hashes, {**hashes, "result.ttl": "unexpected digest"},
              ]),
              patch("builtins.print")):
            batch.main(argv=[])
            with self.assertRaisesRegex(ValueError, "recorded GERBIL submission"):
                batch.main(argv=[])
            self.assertEqual({name: (output / name).read_bytes() for name in expected}, expected)

    def test_official_and_archived_prediction_counts_syntax_and_hashes(self):
        splits = evaluation_reports.report("gerbil_results.json")["splits"]
        archival_manifest = dict(
            line.split()[::-1] for line in (ROOT / "experiments/final/checksums.sha256").read_text(
                encoding="utf-8"
            ).splitlines()
        )
        for split, name, count in zip(splits, batch.OUTPUT_NAMES, (765, 327), strict=True):
            entry = split["integrated"]
            official, archived = SUBMISSION_DIR / name, BASELINE_DIR / name
            with self.subTest(split=split["dataset"]):
                self.assertEqual(ROOT / entry["prediction_file"], official)
                self.assertEqual(entry["prediction_count"], count)
                for path, digest in (
                    (official, entry["local_prediction_sha256"]),
                    (archived, archival_manifest[archived.relative_to(ROOT).as_posix()]),
                ):
                    content = path.read_bytes()
                    self.assertEqual(sha256(content).hexdigest(), digest)
                    self.assertEqual(len(content.splitlines()), count)
                    self.assertEqual(len(Graph().parse(path, format="turtle")), count)
                    self.assertEqual(len(read_predictions(path)), count)
                self.assertEqual(read_predictions(official).keys(), read_predictions(archived).keys())


class FlaskTests(unittest.TestCase):
    def setUp(self):
        self.client = web.app.test_client()

    def test_legacy_api_and_web_batch_consistency(self):
        checker = engine((S2, REDIRECT, S), (S2, P, O), (S, P, O2))
        claim = Claim(uri("claim"), (S, P, O), None)
        with patch.object(web, "checker", checker):
            self.assertEqual(self.client.get("/api/status").json, {"ready": True, "triples": 3})
            payload = dict(subject=S, predicate=P, object=O)
            default = self.client.post("/api/check-fact", json=payload).json
            self.assertEqual(DEFAULT_STRATEGY, "either")
            self.assertEqual(default["strategy"], "either")
            self.assertEqual(default["prediction_score"], score_claims(checker, [claim])[0])
            self.assertEqual((default["status"], default["supported"]), ("redirect_evidence", True))
            self.assertEqual(default["matching_triple"], list(map(str, (S2, P, O))))
            for strategy in ("exact", "forward", "either", "bounded"):
                result = self.client.post("/api/check-fact", json={**payload, "strategy": strategy})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json["prediction_score"], score_claims(checker, [claim], strategy)[0])
                self.assertEqual((result.json["found"], result.json["membership_score"]), (False, 0))
                self.assertEqual(result.json["supported"], bool(result.json["prediction_score"]))
            hit = self.client.post("/api/check-fact", json={**payload, "object": O2})
            self.assertEqual(hit.json["status"], "exact_match")
            self.assertTrue(hit.json["found"])
            self.assertEqual(self.client.post("/api/check-fact", json={**payload, "subject": "bad"}).status_code, 400)
            self.assertEqual(self.client.post("/api/check-fact", json={**payload, "strategy": []}).status_code, 400)
            self.assertEqual(self.client.post("/api/check-fact", json=[]).status_code, 400)
        with patch.object(web, "checker", None):
            self.assertEqual(self.client.post("/api/check-fact", json=payload).status_code, 503)

    def test_api_explains_ambiguous_evidence_and_scopes_proofs_to_default(self):
        payload = dict(subject=S, predicate=P, object=O)
        checker = engine((S, REDIRECT, S2), (S, REDIRECT, S3), (S2, P, O), (S3, P, O))
        with patch.object(web, "checker", checker):
            ambiguous = self.client.post("/api/check-fact", json=payload).json
            self.assertEqual((ambiguous["status"], ambiguous["prediction_score"]), ("ambiguous_evidence", 0))
            self.assertEqual(len(ambiguous["evidence"]), 2)
            self.assertIsNone(ambiguous["matching_triple"])
        checker = engine((S, REDIRECT, S2), (O2, REDIRECT, O), (S2, P, O2))
        with patch.object(web, "checker", checker):
            missed = self.client.post("/api/check-fact", json=payload).json
            self.assertEqual((missed["status"], missed["prediction_score"]), ("insufficient_evidence", 0))
            self.assertEqual(missed["evidence"], [])

    def test_missing_and_empty_evaluation_data(self):
        for report in (None, {}, {"bad": "report"}, ["invalid summary"]):
            with patch.object(evaluation_reports, "report", return_value=report):
                self.assertIn(b"Evaluation reports unavailable", self.client.get("/evaluation").data)
                self.assertIn(b"Error report unavailable", self.client.get("/error-analysis").data)
                self.assertEqual(self.client.get("/evaluation/download/json").status_code, 404)
        self.assertEqual(self.client.get("/reports/unknown.json").status_code, 404)

    def test_official_gerbil_results_are_separate_from_local_metrics(self):
        official = evaluation_reports.report("gerbil_results.json")
        for split, dataset, baseline, integrated in zip(
            official["splits"], ("FoKG 2026 Train", "FoKG 2026 Test"),
            (0.9264, 0.9080), (0.9369, 0.9264), strict=True,
        ):
            self.assertEqual(split["dataset"], dataset)
            self.assertEqual(split["baseline"]["roc_auc"], baseline)
            self.assertEqual(split["integrated"]["roc_auc"], integrated)
        with patch.object(evaluation_reports, "report", side_effect={"gerbil_results.json": official}.get):
            page = self.client.get("/evaluation?approach=two_hop")
            self.assertEqual(page.status_code, 200)
            self.assertIn(b"Official GERBIL ROC-AUC", page.data)
            self.assertIn(b"Evaluation reports unavailable", page.data)
            for split in official["splits"]:
                self.assertIn(split["integrated"]["url"].encode(), page.data)
                self.assertNotIn(split["baseline"]["url"].encode(), page.data)
                screenshot = Path(split["integrated"]["screenshot"]).name
                with self.client.get(f"/screenshots/{screenshot}") as image:
                    self.assertEqual((image.status_code, image.mimetype), (200, "image/png"))
                    self.assertTrue(image.data.startswith(b"\x89PNG"))
            self.assertEqual(self.client.get("/screenshots/web_application.png").status_code, 404)
        response = self.client.get("/reports/gerbil_results.json")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json(), official)
        finally:
            response.close()

    def test_dashboard_errors_filters_and_downloads(self):
        summary = evaluation_reports.report("summary.json")
        dashboard = self.client.get("/evaluation?approach=exact")
        self.assertEqual(dashboard.status_code, 200)
        for value in (b"roc-points", b"93.73%", b"99.11%", b"88.16%", b"0.9331", b"0.9369", b"0.9264"):
            self.assertIn(value, dashboard.data)
        self.assertNotIn(b"Algorithm comparison", dashboard.data)
        predicate = next(iter(summary["by_predicate"]))
        payload = self.client.get("/evaluation/download/json", query_string={"predicate": predicate}).json
        self.assertEqual((payload["predicate"], payload["strategy"]), (predicate, "either"))
        self.assertEqual(payload["metrics"], summary["by_predicate"][predicate]["either"])
        csv_response = self.client.get("/evaluation/download/csv", query_string={"predicate": predicate})
        exported = list(csv.DictReader(io.StringIO(csv_response.get_data(as_text=True))))
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["dataset_scope"], "FoKG labeled training set")
        errors = self.client.get("/error-analysis?approach=exact")
        self.assertIn(b"48 matching records", errors.data)
        self.assertEqual(sum(f"<strong>{count}</strong>".encode() in errors.data for count in (335, 382, 3, 45)), 4)
        for category, count in (("fp", 3), ("fn", 45)):
            response = self.client.get(f"/error-analysis/download?category={category}")
            error_rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))
            self.assertEqual(len(error_rows), count)
            self.assertTrue(all(row["error"] == category and row["prediction"] != row["ground_truth"]
                                for row in error_rows))
        self.assertIn(b"1 matching record", self.client.get("/error-analysis?category=fp&q=STMT_198").data)
        self.assertIn(b"No records match", self.client.get("/error-analysis?category=fp&q=absent").data)
        with patch.object(evaluation_reports, "report", side_effect={"summary.json": summary, "errors.json": {"invalid": []}}.get):
            self.assertIn(b"Error report unavailable", self.client.get("/error-analysis").data)


if __name__ == "__main__":
    unittest.main()
