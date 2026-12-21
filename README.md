# Knowledge Graph Fact Checking

**Foundations of Knowledge Graphs · Mini Project 2026 · Paderborn University**

## Overview

The project checks RDF statements against a frozen DBpedia reference graph. A shared prediction engine powers the Flask fact checker and the batch pipeline for GERBIL submissions. The application displays the RDF evidence behind each decision and provides a training dashboard and error analysis.

## Quick Start

Use Git and 64-bit **Python 3.11** in Windows Command Prompt (CMD). Use the branch command below once `aaliyah-work` is published. For a merged release, omit `--branch aaliyah-work`. [Python 3.11 on Windows](https://docs.python.org/3.11/using/windows.html)

```cmd
git clone --branch aaliyah-work https://github.com/bavdaneashwini/FoKG-2026-Mini-Project.git
cd FoKG-2026-Mini-Project
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import gzip, shutil; src = gzip.open('datasets/reference-kg-v3.nt.gz', 'rb'); dst = open('datasets/reference-kg-v3.nt', 'xb'); shutil.copyfileobj(src, dst); dst.close(); src.close()"
.\.venv\Scripts\python.exe -B -u app.py
```

Once the graph loads, open the [Fact Checker](http://127.0.0.1:8000/).

## Results

| FoKG 2026 split | Statements | Official ROC-AUC | GERBIL experiment | Screenshot |
|---|---:|---:|---|---|
| Train | 765 | **0.9369** | [Training result](https://gerbil-kbc.aksw.org/gerbil/experiment?id=202612120000) | [Training screenshot](screenshots/gerbil_integrated_train.png) |
| Test | 327 | **0.9264** | [Test result](https://gerbil-kbc.aksw.org/gerbil/experiment?id=202612120001) | [Test screenshot](screenshots/gerbil_integrated_test.png) |

| Local training metric | Result |
|---|---:|
| Accuracy | 93.73% |
| Precision | 99.11% |
| Recall | 88.16% |
| F1-score | 93.31% |
| ROC-AUC | 0.9369 |

The labeled training set produced 335 true positives, 382 true negatives, 3 false positives, and 45 false negatives. GERBIL holds the test labels and reports the test ROC-AUC.

## Data and Method

FoKG 2026 supplies RDF reified claims across 11 DBpedia predicates. The training split has 380 true and 385 false labels. The frozen reference graph contains **2,351,211 distinct triples**. The team built it by merging a supplied graph with incoming and outgoing DBpedia triples around entities in both splits. The snapshot supports offline scoring.

1. Return a score of **1** when the original subject–predicate–object triple appears in the graph.
2. On a miss, consider one `dbo:wikiPageRedirects` edge in either direction at the subject or object. Keep the predicate fixed. Score **1** when the qualifying evidence leads to a unique graph triple, the qualifying redirect sources have no branches, and the search finishes within its bounds.
3. Return **0** when the graph provides insufficient evidence. The checker displays supporting RDF triples or available ambiguous candidates.

Missing or outdated triples and redirects between related entities can affect decisions. The team identified redirect opportunities on the labeled training set, and graph enrichment used entities from both course splits. Future evaluation could use an independent benchmark and a graph frozen before selecting evaluation entities.

## Installation and Setup

If the Windows launcher cannot find Python 3.11, use the full path to its executable in double quotes in place of `py -3.11`.

Git includes `datasets/reference-kg-v3.nt.gz` and the evaluation reports under `experiments/redirect_evaluation/reports/`. Flask uses those reports and the extracted graph at `datasets/reference-kg-v3.nt`. The Quick Start extraction runs once. If the extracted graph already exists, skip that command and verify the file.

```cmd
.\.venv\Scripts\python.exe -m pip check
certutil -hashfile datasets\reference-kg-v3.nt.gz SHA256
certutil -hashfile datasets\reference-kg-v3.nt SHA256
```

Compare the digests with the [archive checksum](experiments/final/archive-checksum.sha256) and [input checksums](experiments/final/checksums.sha256).

Batch prediction reads `datasets/train-data-26.txt` (765 statements) and `datasets/test-data-26.txt` (327 statements). If both files are already present, either locally or in an authorized bundled release, proceed directly to the checksum check. If a file is missing, obtain it from the official course mini-project materials or the course staff and save it at the path above. [Foundations of Knowledge Graphs on PANDA](https://panda.uni-paderborn.de/course/view.php?id=72304)

```cmd
certutil -hashfile datasets\train-data-26.txt SHA256
certutil -hashfile datasets\test-data-26.txt SHA256
```

Compare both digests with the input checksums above before generating predictions.

## Run the Application

Wait for the terminal to report `Loaded 2,351,211 triples`. Previous launches loaded the graph in about 2½ to 4 minutes. Startup time depends on hardware. Press **Ctrl+C** in the terminal running Flask to stop it. To restart, rerun Quick Start’s `app.py` command from the repository root.

| Page | URL |
|---|---|
| Fact Checker | [localhost:8000](http://127.0.0.1:8000/) |
| Evaluation | [localhost:8000/evaluation](http://127.0.0.1:8000/evaluation) |
| Error Analysis | [localhost:8000/error-analysis](http://127.0.0.1:8000/error-analysis) |
| Methodology | [localhost:8000/methodology](http://127.0.0.1:8000/methodology) |

[Fact-checker screenshot](screenshots/integrated-checker.png) · [Desktop dashboard](screenshots/integrated-evaluation.png) · [Mobile dashboard](screenshots/integrated-evaluation-mobile.png)

### Try two RDF claims

Select **Film director** or **Redirected college name**, then click **Check fact**. You can also enter the URIs below.

| Field | Exact match | Redirect-assisted match |
|---|---|---|
| Subject URI | `http://dbpedia.org/resource/Haunted_Valley` | `http://dbpedia.org/resource/St._Paul's_University_College` |
| Predicate URI | `http://dbpedia.org/ontology/director` | `http://dbpedia.org/ontology/affiliation` |
| Object URI | `http://dbpedia.org/resource/George_Marshall_(director)` | `http://dbpedia.org/resource/University_of_Waterloo` |
| Expected prediction | `1` (Exact match) | `1` (Redirect-backed evidence), with exact membership `0` |
| Expected evidence | The graph contains the submitted triple. | The subject redirects via `dbo:wikiPageRedirects` to `http://dbpedia.org/resource/United_College,_Waterloo`. The affiliation triple uses that resolved subject with the original predicate and object. |

## Generate and Submit Predictions

The default batch command uses the same redirect-aware rule as the app and verifies the generated files against the recorded submission hashes before writing them.

```cmd
.\.venv\Scripts\python.exe -B -u generate_predictions.py
certutil -hashfile resultFile\result_train.ttl SHA256
certutil -hashfile resultFile\result.ttl SHA256
```

| Reference dataset | Output file | Predictions |
|---|---|---:|
| FoKG 2026 Train | [`resultFile/result_train.ttl`](resultFile/result_train.ttl) | 765 |
| FoKG 2026 Test | [`resultFile/result.ttl`](resultFile/result.ttl) | 327 |

In the GERBIL submission form, select **Fact Checking**, enter a system name and contact email, and upload one prediction file. Select its matching **Reference dataset**, review the terms, and click **Run Experiment**. Repeat for the other split. [GERBIL submission form](https://gerbil-kbc.aksw.org/gerbil/config) · [Submission checksums](experiments/redirect_evaluation/reports/gerbil_results.json)

## Repository Layout

| Path | Purpose |
|---|---|
| `prediction.py` | Shared RDF scoring and evidence |
| `app.py`, `templates/`, `static/` | Flask checker and evaluation pages |
| `generate_predictions.py`, `factCheck.py` | Batch scoring and Turtle validation |
| `datasets/`, `resultFile/` | Reference graph archive, local course inputs, and official submissions |
| `experiments/`, `tests/` | Research artifacts and regression tests |

## Testing

```cmd
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B -m unittest discover -s experiments/error_analysis -v
```

Expect **23 passing tests** across the two suites.

## Team

| Team member | GitHub |
|---|---|
| Ashwini Bavdane | [@bavdaneashwini](https://github.com/bavdaneashwini) |
| Aaliyah Javed Shaikh | [@aaliyah2003](https://github.com/aaliyah2003) |
| Adithi Damodar Shetty | [@adithishetty31](https://github.com/adithishetty31) |

The research notes document the earlier experiments, source attribution, and academic disclosure. [Research notes and reproducibility](experiments/research-notes.md) · [DBpedia](https://www.dbpedia.org/)
