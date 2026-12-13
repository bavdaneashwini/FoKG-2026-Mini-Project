"""The local FoKG fact checker, evidence explorer and evaluation pages."""

import json
from pathlib import Path
from time import perf_counter

from flask import Flask, Response, abort, jsonify, render_template, request, send_from_directory
from rdflib import Graph

import evaluation_reports as reports
from prediction import DEFAULT_STRATEGY, FactChecker, STRATEGIES, TERMS

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16384
checker = None

STATUSES = {
    "exact_match": "Exact match",
    "redirect_evidence": "Redirect-backed evidence",
    "ambiguous_evidence": "Ambiguous evidence",
    "insufficient_evidence": "Insufficient evidence",
}
TRAINING_SCOPE = "FoKG labeled training set"
RESULT_SCREENSHOTS = {"gerbil_integrated_train.png", "gerbil_integrated_test.png"}
app.add_template_filter(reports.display_name, "rdf_name")


def load_graph(path=ROOT / "datasets/reference-kg-v3.nt"):
    global checker
    if checker is None:
        checker = FactChecker(Graph().parse(path, format="nt"))
    return checker


@app.get("/")
def home():
    return render_template("index.html", page="checker")


@app.get("/api/status")
def status():
    return jsonify(ready=checker is not None, triples=len(checker.graph) if checker is not None else 0)


@app.post("/api/check-fact")
def check_fact():
    if checker is None:
        return jsonify(error="Knowledge graph not loaded"), 503
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Expected a JSON object"), 400
    strategy = data.get("strategy", DEFAULT_STRATEGY)
    if not isinstance(strategy, str) or strategy not in STRATEGIES:
        return jsonify(error="Unknown prediction strategy"), 400
    try:
        prediction = checker.predict(*(data.get(key) for key in TERMS))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    presentation = prediction.as_dict(strategy)
    supported = bool(prediction.scores[strategy])
    matching = {item.triple for item in prediction.evidence_for(strategy)}
    matching_triple = prediction.original if prediction.exact else None
    if supported and len(matching) == 1:
        matching_triple = next(iter(matching))
    return jsonify(
        **presentation,
        found=prediction.exact,
        membership_score=int(prediction.exact),
        supported=supported,
        message="Supported by the reference graph" if supported else "Insufficient evidence to support the claim",
        strategy=strategy,
        prediction_score=prediction.scores[strategy],
        verification_method=STATUSES[presentation["status"]],
        matching_triple=matching_triple,
        alternative_objects=checker.alternative_objects(prediction.original),
    )


@app.errorhandler(413)
def too_large(error):
    return jsonify(error="Fact check request is too large"), 413


def evaluation_context():
    summary = reports.report("summary.json")
    if not isinstance(summary, dict) or not all(
        isinstance(summary.get(key), dict) for key in ("overall", "by_predicate", "dataset")
    ) or not summary["overall"].get(DEFAULT_STRATEGY):
        summary = {}
    predicates = {term: group[DEFAULT_STRATEGY] for term, group in summary.get("by_predicate", {}).items()}
    predicate = request.args.get("predicate", "all")
    if predicate not in predicates:
        predicate = "all"
    selected = summary.get("overall", {}).get(DEFAULT_STRATEGY) if predicate == "all" else predicates[predicate]
    return dict(summary=summary, predicate=predicate, predicates=predicates, selected=selected)


@app.get("/evaluation")
def evaluation():
    official = reports.report("gerbil_results.json")
    gerbil_splits = [
        {"dataset": split["dataset"], **split["integrated"], "image": Path(split["integrated"]["screenshot"]).name}
        for split in official.get("splits", [])
    ] if isinstance(official, dict) else []
    return render_template("evaluation.html", page="evaluation", gerbil_splits=gerbil_splits, **evaluation_context())


@app.get("/screenshots/<name>")
def official_screenshot(name):
    if name not in RESULT_SCREENSHOTS:
        abort(404)
    return send_from_directory(ROOT / "screenshots", name)


@app.get("/evaluation/download/<format>")
def evaluation_download(format):
    context = evaluation_context()
    if not context["selected"]:
        abort(404)
    if format == "json":
        return Response(json.dumps({"predicate": context["predicate"], "strategy": DEFAULT_STRATEGY,
                                    "dataset_scope": TRAINING_SCOPE, "metrics": context["selected"]}, indent=2),
                        mimetype="application/json",
                        headers={"Content-Disposition": "attachment; filename=evaluation.json"})
    if format != "csv":
        abort(404)
    metric_fields = ["claims", "positives", "negatives", "accuracy", "precision", "recall", "f1",
                     "roc_auc", "tn", "fp", "fn", "tp"]
    columns = ["strategy", "predicate", "dataset_scope", *metric_fields]
    row = {"strategy": DEFAULT_STRATEGY, "predicate": context["predicate"], "dataset_scope": TRAINING_SCOPE,
           **{field: context["selected"][field] for field in metric_fields}}
    return Response(reports.make_csv([row], columns), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=evaluation.csv"})


def error_context():
    context = evaluation_context()
    category = request.args.get("category", "all")
    if category not in reports.CATEGORIES:
        category = "all"
    query = request.args.get("q", "").strip()[:250]
    records = reports.report("errors.json")
    available = isinstance(records, list) and bool(context["summary"])
    rows = reports.error_selection(records, context["predicate"], category, query.casefold()) if available else []
    return dict(**context, categories=reports.CATEGORIES, category=category, query=query,
                available=available, rows=rows, statuses=STATUSES)


@app.get("/error-analysis")
def errors():
    return render_template("error_analysis.html", page="errors", **error_context())


@app.get("/error-analysis/download")
def errors_download():
    context = error_context()
    if not context["available"]:
        abort(404)
    columns = ["statement_id", "subject", "predicate", "object", "ground_truth", "prediction",
               "error", "verification", "rdf_evidence", "alternative_objects"]
    rows = [{
        **{key: row[key] for key in columns[:4]}, "ground_truth": row["label"],
        "prediction": row["decision"], "error": row["error"], "verification": row["method"],
        "rdf_evidence": json.dumps(row["evidence"], ensure_ascii=False),
        "alternative_objects": json.dumps(row.get("alternative_objects", []), ensure_ascii=False),
    } for row in context["rows"]]
    return Response(reports.make_csv(rows, columns), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=filtered_errors.csv"})


@app.get("/reports/<name>")
def download_report(name):
    if name not in reports.DOWNLOADS:
        abort(404)
    return send_from_directory(reports.REPORT_DIR, name, as_attachment=True)


@app.get("/methodology")
def methodology():
    summary = reports.report("summary.json")
    dataset = summary.get("dataset") if isinstance(summary, dict) else None
    return render_template("methodology.html", page="methodology", dataset=dataset)


if __name__ == "__main__":
    start = perf_counter()
    print("Loading enriched reference KG...")
    load_graph()
    print(f"Loaded {len(checker.graph):,} triples in {perf_counter() - start:.2f} seconds")
    app.run(host="127.0.0.1", port=8000, debug=False)
