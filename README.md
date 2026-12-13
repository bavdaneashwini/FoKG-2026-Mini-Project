# Knowledge Graph Fact Checking

## Foundations of Knowledge Graphs — Mini Project 2026

Paderborn University

**Redirect-Aware RDF Fact Checking using DBpedia Knowledge Graphs**

## Project Overview

Our project checks RDF statements against a local DBpedia reference graph and shows the triples that support each prediction. The Flask application lets users verify individual claims and inspect the team's evaluation. The batch pipeline uses the same prediction engine to produce submissions for GERBIL.

## Problem Statement and Objectives

A true statement can be absent from a knowledge graph or stored under a different entity identifier. The system checks whether the reference graph supports a claim, resolves alternate identifiers through DBpedia redirects, and exposes the RDF evidence behind each decision. We evaluate the system on the FoKG 2026 datasets and provide a reproducible procedure for generating both official prediction files.

## System Architecture

```mermaid
flowchart LR
    Web["Flask fact checker"] --> Engine["Shared prediction engine"]
    Data["FoKG train and test statements"] --> Batch["Batch prediction"]
    Batch --> Engine
    Graph["Frozen DBpedia reference graph"] --> Engine
    Engine --> Evidence["Score and RDF evidence"]
    Evidence --> Web
    Engine --> Files["Train and test Turtle files"]
    Files --> GERBIL["Official GERBIL evaluation"]
    Files --> Local["Local training diagnostics"]
    GERBIL --> Dashboard["Evaluation dashboard"]
    Local --> Dashboard
```

## Dataset Description

| Split | Statements | Available truth labels |
|---|---:|---|
| FoKG 2026 Train | 765 | 380 true and 385 false |
| FoKG 2026 Test | 327 | Held by GERBIL |

The course files use RDF reification. Each claim has a statement URI and records for `rdf:subject`, `rdf:predicate`, and `rdf:object`. The training file also records `swc:hasTruthValue`. Claim identifiers can be reused across splits, so the two prediction files are generated and validated separately.

For example, the RDF triple below expresses the claim that George Marshall directed *Haunted Valley*.

```turtle
@prefix dbr: <http://dbpedia.org/resource/> .
@prefix dbo: <http://dbpedia.org/ontology/> .

dbr:Haunted_Valley dbo:director <http://dbpedia.org/resource/George_Marshall_(director)> .
```

The 11 benchmark predicates are `academicDiscipline`, `affiliation`, `award`, `birthPlace`, `chancellor`, `city`, `deathPlace`, `director`, `producer`, `productionCompany`, and `starring`.

## Knowledge Graph Construction

The reference snapshot contains **2,351,211 distinct RDF triples**. The team merged the supplied graph with incoming and outgoing statements retrieved from the DBpedia SPARQL endpoint for entities in both course splits. The enrichment retained URI-to-URI triples whose predicate was in the DBpedia ontology or was `rdf:type`. The merge removed duplicate triples. The retrieval used entity identifiers from both splits and did not require their test truth labels. The frozen snapshot supports offline scoring and reproducibility.

## Methodology and Redirect-Aware Entity Resolution

Exact matches provide direct evidence. When a triple is absent, the checker uses indexes over `dbo:wikiPageRedirects` to investigate alternate identifiers. A **forward** traversal follows the stored redirect. A **reverse** traversal finds a resource that redirects to the current identifier. The selected rule accepts one redirect step at the subject or the object if the resulting RDF triple preserves the original predicate and exists in the graph.

For example, the graph has a redirect from St. Paul’s University College to United College, Waterloo, and stores the affiliation with the University of Waterloo under the United College identifier. The application displays the actual stored redirect and affiliation triples.

The shared evidence search bounds each traversal at two edges and 48 trails per direction per endpoint. It skips revisits on a trail. The selected scoring rule gives a positive decision only to an exact triple or a qualifying single-step proof. The redirect search must finish without truncation, the qualifying proofs must identify one distinct matching triple, and none of their redirect sources may branch.

## Fact-Checking Algorithm

```mermaid
flowchart TD
    Input["Validate subject, predicate, and object URIs"] --> Exact{"Exact triple in the graph?"}
    Exact -- Yes --> Direct["Score 1 with the exact RDF triple"]
    Exact -- No --> Search["Search local redirects at each endpoint"]
    Search --> Candidate["Check single-step substitutions with the original predicate"]
    Candidate --> Unique{"Unique matching triple, no branching or truncation?"}
    Unique -- Yes --> Redirect["Score 1 with the redirect and matching RDF triples"]
    Unique -- No --> Unresolved["Score 0 and show any ambiguous candidates"]
```

A score of 1 indicates sufficient graph evidence under this rule. A score of 0 leaves the claim unresolved under the open-world assumption. The output is a binary evidence score.

## Technologies Used

Python 3.11 runs the application and batch workflow. RDFLib parses RDF and provides the graph index. Flask, Jinja, CSS, and JavaScript provide the evidence and evaluation interface. NumPy and scikit-learn support empirical evaluation. GERBIL computes the official benchmark scores.

## Project Directory Structure

```text
app.py                          Flask application
prediction.py                   Shared prediction and RDF evidence engine
generate_predictions.py         Standard batch entry point
factCheck.py                    Batch scoring and Turtle validation
evaluation_metrics.py           Metrics and ROC coordinates
evaluation_reports.py           Saved report access and filtering
build_reference_kg.py           Historical DBpedia enrichment
recover_reference_kg.py         Historical snapshot recovery
analyze_data.py                  Dataset and graph coverage analysis
datasets/                       Frozen graph archive and local course inputs
resultFile/                     Official training and test submissions
templates/, static/              Application pages and assets
screenshots/                    Application and GERBIL screenshots
tests/                          Shared-engine, batch, and Flask regression tests
experiments/                    Research methods, results, and reproducibility files
```

## Installation and Setup

Install **Python 3.11** and run these commands from the repository root in PowerShell.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

If the Windows launcher cannot find Python 3.11, use the full path to its executable in place of `py -3.11`. On macOS or Linux, use `python3.11 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

The application loads the extracted graph. Check the archive hash against the [graph archive manifest](experiments/final/archive-checksum.sha256), then extract the snapshot once. The command creates a new file and refuses to replace an existing graph.

```powershell
Get-FileHash datasets/reference-kg-v3.nt.gz -Algorithm SHA256
.\.venv\Scripts\python.exe -c "import gzip, shutil; src = gzip.open('datasets/reference-kg-v3.nt.gz', 'rb'); dst = open('datasets/reference-kg-v3.nt', 'xb'); shutil.copyfileobj(src, dst); dst.close(); src.close()"
```

For batch scoring, place `train-data-26.txt` and `test-data-26.txt` in `datasets/`. Obtain them from the course distribution or the [original project data directory](https://github.com/bavdaneashwini/FoKG-2026-Fact-Checker/tree/fact-checker/datasets). Compare the hashes of the extracted graph and the course files with the [input manifest](experiments/final/checksums.sha256).

```powershell
Get-FileHash datasets/reference-kg-v3.nt,datasets/train-data-26.txt,datasets/test-data-26.txt -Algorithm SHA256
```

## Running the Application

```powershell
.\.venv\Scripts\python.exe -B -u app.py
```

Open the application after the terminal reports that graph loading is complete. RDF parsing can take several minutes. The dashboard and error analysis use saved reports, and the fact checker uses the local snapshot.

| Page | Local address |
|---|---|
| Fact Checker | [localhost:8000](http://127.0.0.1:8000/) |
| Evaluation | [localhost:8000/evaluation](http://127.0.0.1:8000/evaluation) |
| Error Analysis | [localhost:8000/error-analysis](http://127.0.0.1:8000/error-analysis) |
| Methodology | [localhost:8000/methodology](http://127.0.0.1:8000/methodology) |

## Generating Prediction Files

Run the standard command from the repository root. It uses the same either-direction redirect rule as the application and verifies both generated SHA-256 digests against the official run record before writing the official files.

```powershell
.\.venv\Scripts\python.exe -B -u generate_predictions.py
Get-FileHash resultFile/result_train.ttl,resultFile/result.ttl -Algorithm SHA256
```

| Reference dataset | Submission file | Predictions |
|---|---|---:|
| FoKG 2026 Train | [`result_train.ttl`](resultFile/result_train.ttl) | 765 |
| FoKG 2026 Test | [`result.ttl`](resultFile/result.ttl) | 327 |

Each Turtle record pairs the original statement identifier with `http://swc2017.aksw.org/hasTruthValue` and a typed `xsd:double` literal. The [GERBIL run record](experiments/redirect_evaluation/reports/gerbil_results.json) contains the submitted file digests. For a different input snapshot, pass `--output-dir` to write the resulting predictions separately.

## Experimental Results

### Local Training Performance

| Metric | Result |
|---|---:|
| Accuracy | 93.73% |
| Precision | 99.11% |
| Recall | 88.16% |
| F1-score | 93.31% |
| ROC-AUC | 0.9369 |

Accuracy is the share of correct decisions. Precision measures the share of positive decisions that are correct, recall measures the share of true claims detected, and F1 is the harmonic mean of precision and recall. ROC-AUC summarizes the true-positive and false-positive rates over score thresholds. The training metrics use all 765 labeled statements.

| Training confusion matrix | Predicted false | Predicted true |
|---|---:|---:|
| Actual false | 382 true negatives | 3 false positives |
| Actual true | 45 false negatives | 335 true positives |

### Official GERBIL Evaluation

Both runs use GERBIL's **Fact Checking** task, with one prediction file and its matching reference dataset per experiment. GERBIL reports ROC-AUC. The accuracy and confusion matrix above describe the labeled training set.

| Reference dataset | Statements | ROC-AUC | Official experiment |
|---|---:|---:|---|
| FoKG 2026 Train | 765 | **0.9369** | [Training result](https://gerbil-kbc.aksw.org/gerbil/experiment?id=202612120000) |
| FoKG 2026 Test | 327 | **0.9264** | [Testing result](https://gerbil-kbc.aksw.org/gerbil/experiment?id=202612120001) |

![Official GERBIL result for FoKG 2026 Train with ROC-AUC 0.9369](screenshots/gerbil_integrated_train.png)

![Official GERBIL result for FoKG 2026 Test with ROC-AUC 0.9264](screenshots/gerbil_integrated_test.png)

## Application Screenshots

![Fact checker displaying the redirect and matching RDF evidence for a university affiliation](screenshots/integrated-checker.png)

The evaluation dashboard is shown at [desktop](screenshots/integrated-evaluation.png) and [mobile](screenshots/integrated-evaluation-mobile.png) widths.

## Testing and Reproducibility

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B -m unittest discover -s experiments/error_analysis -v
```

The standard prediction command and the recorded hashes verify the official pair. The [local report](experiments/redirect_evaluation/reports/summary.json) retains predicate-level diagnostics and the training ROC coordinates. For the preserved exact-lookup regression and research reproduction commands, see the [research notes](experiments/research-notes.md).

## Limitations and Future Work

- The snapshot has incomplete coverage and can contain outdated or incorrect triples. Several incoming enrichment batches failed, which limits coverage.
- DBpedia redirects can connect closely related topics. A redirect is evidence for an identifier substitution and can still introduce a semantic error.
- The team identified redirect opportunities on the labeled training set. The snapshot contains neighborhoods of entities from both course splits. The official test ROC-AUC describes this FoKG split with this graph snapshot.
- The dataset uses binary labels and the system emits binary evidence scores. A future study could evaluate the rule on an independent benchmark with a graph frozen before identifying evaluation entities.

## Team Members

| Team member | GitHub |
|---|---|
| Ashwini Bavdane | [@bavdaneashwini](https://github.com/bavdaneashwini) |
| Aaliyah Javed Shaikh | [@aaliyah2003](https://github.com/aaliyah2003) |

## References

- The RDF 1.1 data model. [W3C RDF 1.1 Concepts and Abstract Syntax](https://www.w3.org/TR/rdf11-concepts/)
- Background knowledge and entity redirects. [DBpedia](https://www.dbpedia.org/) · [DBpedia SPARQL endpoint](https://dbpedia.org/sparql)
- Fact-checking evaluation. [GERBIL](https://gerbil-kbc.aksw.org/gerbil/)
- RDF parsing and graph access. [RDFLib documentation](https://rdflib.readthedocs.io/)
- Initial project starting point and research provenance. [Ankita Hegde’s Fact-Checker](https://github.com/Ankita-Hegde/Fact-Checker) · [Research notes](experiments/research-notes.md)
