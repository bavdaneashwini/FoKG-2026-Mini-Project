# Knowledge Graph Fact Checker — FoKG 2026

**Foundations of Knowledge Graphs**

Paderborn University

Winter Term 2026/2027

## 1. Project Overview

This project implements a knowledge graph-based fact-checking system that evaluates the veracity of RDF statements represented as subject–predicate–object triples.

For each input statement, the system generates a veracity score between 0 and 1. The generated predictions are evaluated using the GERBIL benchmarking platform and the Area Under the Receiver Operating Characteristic Curve (ROC-AUC).

The project investigates the impact of knowledge graph coverage, knowledge graph embeddings, structural feature engineering and machine learning on fact-checking performance.

## 2. Results

The final experimental implementation achieved:

| Metric | Result |
|---|---:|
| GERBIL Training ROC-AUC | 0.9264 |
| GERBIL Testing ROC-AUC | 0.9080 |
| Training accuracy | 92.68% |
| Training precision | 99.09% |
| Training recall | 86.05% |
| Training F1-score | 0.9211 |

### GERBIL Experiments

- Training: https://gerbil-kbc.aksw.org/gerbil/experiment?id=202612090007
- Testing: https://gerbil-kbc.aksw.org/gerbil/experiment?id=202612090008

The test ROC-AUC exceeds the numerical course threshold of 0.60.

## 3. Dataset

The project uses the FoKG 2026 fact-checking datasets.

| Dataset | Statements |
|---|---:|
| Training | 765 |
| Testing | 327 |
| True training statements | 380 |
| False training statements | 385 |
| Target relations | 11 |

The datasets contain RDF reified statements involving DBpedia entities and ontology relations.

The evaluated relations are:

- academicDiscipline
- affiliation
- award
- birthPlace
- chancellor
- city
- deathPlace
- director
- producer
- productionCompany
- starring

## 4. Methodology

### V1 — Knowledge Graph Embeddings and Machine Learning

The initial implementation was adapted from a previous-year fact-checking project.

The approach used TransE embeddings, semantic and structural features, and an ensemble of machine learning classifiers:

- Gradient Boosting
- Random Forest
- Logistic Regression
- Ridge Classifier
- Support Vector Machine

The original reference knowledge graph contained one million triples.

The baseline achieved a GERBIL test ROC-AUC of 0.5166.

### V2 — Improved Feature Engineering

The second implementation reused the trained TransE embeddings and introduced 88 features, including embedding availability, relation-specific connectivity, neighborhood similarity, two-hop connectivity and explicit relation encoding.

Five-fold stratified cross-validation and out-of-fold predictions were used for development evaluation.

The weighted ensemble achieved a training ROC-AUC of 0.5653, confirmed through GERBIL.

The results indicated that additional features alone were insufficient to overcome the limited coverage of the original reference knowledge graph.

### V3 — Knowledge Graph Enrichment

The reference knowledge graph was enriched using background knowledge retrieved from the public DBpedia SPARQL endpoint.

Endpoint: https://dbpedia.org/sparql

The enrichment process retrieved incoming and outgoing RDF triples associated with entities appearing in the supplied training and testing datasets.

Only URI-based triples involving DBpedia ontology predicates or RDF type were retained.

Downloaded results were cached locally to support recovery and reproducibility.

The retrieval process did not use test truth labels or insert candidate statements as assumed true facts.

The original and retrieved triples were merged, and duplicate triples were removed.

### Knowledge Graph Statistics

| Metric | Original KG | Enriched KG |
|---|---:|---:|
| Triples | 1,000,000 | 2,351,211 |
| Entities | 785,835 | 1,499,371 |
| Relations | 368 | 417 |
| Training entity coverage | 38.71% | 100.00% |
| Testing entity coverage | 37.04% | 99.81% |
| Complete training fact coverage | 14.64% | 100.00% |
| Complete testing fact coverage | 15.90% | 99.69% |

Complete fact coverage indicates that both entities and the predicate occur in the reference knowledge graph. It does not imply that the complete candidate triple is present.

### V3.1 — Direct Knowledge Graph Fact Checking

The final experimental approach evaluates whether an input RDF triple exists in the enriched reference knowledge graph.

For a candidate triple (s, p, o):

- Return 1.0 if the triple exists in the reference knowledge graph.
- Return 0.0 otherwise.

This is a binary evidence-based scoring method rather than a calibrated probability estimator.

Under the Open World Assumption, the absence of a triple does not logically establish that the statement is false.

## 5. Experimental Comparison

| Experiment | Training evaluation | GERBIL Test AUC |
|---|---:|---:|
| V1 — TransE ensemble | 0.5663 (best individual CV classifier) | 0.5166 |
| V2 — Improved feature engineering | 0.5653 (OOF ensemble) | Not evaluated |
| V3.1 — Direct KG membership | 0.9264 | 0.9080 |

The final approach improved test ROC-AUC by 39.14 percentage points compared with the original baseline.

The training evaluation methods differ across experiments and should be interpreted accordingly.

## 6. Installation

Python 3.11 is recommended. Repository access is required if private.

```bash
git clone --branch fact-checker https://github.com/bavdaneashwini/FoKG-2026-Fact-Checker.git
cd FoKG-2026-Fact-Checker
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

## 7. Data Preparation

The repository includes `datasets/train-data-26.txt`, `datasets/test-data-26.txt` and `datasets/reference-kg-v3.nt.gz`.

Verify and extract the supplied snapshot:

```bash
shasum -a 256 -c experiments/final/archive-checksum.sha256
gzip -dc datasets/reference-kg-v3.nt.gz > datasets/reference-kg-v3.nt
```

The extracted graph contains 2,351,211 unique triples. No additional downloads or training are needed.

### Historical enrichment and recovery (not required for execution)

The scripts `recover_reference_kg.py` and `build_reference_kg.py` are provided for transparency only. Do not execute them to reproduce the final predictions. Recovery requires the original reference graph and cached DBpedia retrieval data, which are not included. New retrieval requires internet access and may produce a different graph.

The original retrieval produced 205 successful batch-direction downloads out of 238; all outgoing batches succeeded and 33 incoming batches failed. The recovered cache contained 1,361,565 unique DBpedia triples. The merged graph contained 2,351,211 unique triples.

## 8. Running the Fact Checker

From the repository root, execute:

```bash
python factCheck.py
```

The final implementation requires no embedding retraining or machine learning model training.

It generates:

```text
resultFile/
├── result_train.ttl
└── result.ttl
```

The training result contains 765 predictions.

The testing result contains 327 predictions.

Each prediction uses the original statement URI and the required truth-value predicate with an RDF double literal.

## 9. GERBIL Evaluation

GERBIL submission page:

https://gerbil-kbc.aksw.org/gerbil/config

For training evaluation, select Fact Checking and FoKG 2026 Train, then upload `resultFile/result_train.ttl`.

For testing evaluation, select Fact Checking and FoKG 2026 Test, then upload `resultFile/result.ttl`.

The training and testing prediction files must be submitted separately.

## 10. Repository Structure

```text
FoKG-2026-Fact-Checker/
├── factCheck.py
├── factCheck_v3_direct.py
├── app.py
├── generate_predictions.py
├── build_reference_kg.py
├── recover_reference_kg.py
├── analyze_data.py
├── requirements.txt
├── README.md
├── datasets/
│   ├── train-data-26.txt
│   ├── test-data-26.txt
│   └── reference-kg-v3.nt.gz
├── resultFile/
│   ├── result_train.ttl
│   └── result.ttl
├── templates/index.html
├── screenshots/
└── experiments/final/
    ├── checksums.sha256
    └── archive-checksum.sha256
```

Historical V1 and V2 experiment files are not included in the final working tree.

## 11. Limitations

- Knowledge graph membership is not equivalent to logical truth.
- Missing triples may represent valid facts that are absent from the reference graph.
- DBpedia may contain incorrect or outdated information.
- The enriched graph has incomplete incoming-neighborhood retrieval due to endpoint failures.
- The final implementation produces binary scores rather than calibrated probabilities.
- Retrieval was conditioned on entities from both training and testing datasets.
- External knowledge retrieval and direct triple lookup must comply with the course evaluation rules.
- Exact reconstruction of the enrichment process requires the original knowledge graph and cached DBpedia snapshot. Final predictions can be reproduced using the included enriched graph.

## 12. Conclusion

The experiments demonstrate the importance of relevant knowledge graph coverage for fact checking.

Although embedding-based and machine learning approaches were investigated, the most successful experimental configuration used direct triple membership in an enriched knowledge graph.

The resulting system achieved a GERBIL test ROC-AUC of 0.9080 while avoiding additional embedding training.

## 13. Acknowledgements and References

The initial implementation was adapted from:

https://github.com/Ankita-Hegde/Fact-Checker

The previous implementation provided the starting architecture for the TransE-based machine learning experiments. The adaptation introduced dataset analysis, improved feature engineering, out-of-fold evaluation, DBpedia enrichment, cached graph recovery and direct knowledge graph fact checking.

Reuse and redistribution of the original implementation are subject to the applicable permissions and licensing conditions.

Additional resources:

- DBpedia: https://www.dbpedia.org/
- GERBIL: https://gerbil-kbc.aksw.org/gerbil/
- RDFLib: https://rdflib.readthedocs.io/
- PyKEEN: https://pykeen.readthedocs.io/
- Scikit-learn: https://scikit-learn.org/

AI-assisted coding and documentation were used during development. Any additional disclosure required by the course must be included before submission.

## 14. Web Application

The project includes a Flask-based interface for checking RDF triples

against the enriched reference knowledge graph.

Start the application from the repository root:

```bash
python app.py
```

Open http://127.0.0.1:8000 in a web browser.

Example input:

- Subject: http://dbpedia.org/resource/Haunted_Valley
- Predicate: http://dbpedia.org/ontology/director
- Object: http://dbpedia.org/resource/George_Marshall_\(director\)

Expected result:

- Supported by reference KG
- Graph membership score: 1

A missing triple receives a membership score of 0, but its truth

remains unknown under the Open World Assumption.

The application uses a fixed local knowledge graph and does not

require live DBpedia requests during fact checking.

## 15. Reproducibility Verification

The final implementation was tested in a fresh Python 3.11 environment on macOS ARM64 and in an independent GitHub clone without manually copying datasets. After completing Sections 6 and 7, run:

```bash
python factCheck.py
grep -v ' datasets/reference-kg.nt$' experiments/final/checksums.sha256 | shasum -a 256 -c -
```

Expected results: 2,351,211 graph triples, 765 training predictions, 327 testing predictions, training ROC-AUC 0.9264 and training accuracy 0.9268. All five available file checksums matched in the independent clone. The original graph checksum is retained for historical provenance but excluded from this check because that graph is not included.

No PyTorch, PyKEEN, pretrained embeddings, saved machine learning models or live DBpedia requests are required for final execution.

## 16. Screenshots

### GERBIL Training Evaluation

![GERBIL Training](screenshots/gerbil_train.png)

### GERBIL Testing Evaluation

![GERBIL Testing](screenshots/gerbil_test.png)

### Fact Checker Web Application

![Web Application](screenshots/web_application.png)
