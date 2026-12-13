# Historical two-hop experiment — Evidence and error analysis

From the repository root in PowerShell, with the local graph extracted and the labeled course file available, run:

```powershell
.\.venv\Scripts\python.exe -B -u .\experiments\error_analysis\analyze_errors.py
.\.venv\Scripts\python.exe -B -m unittest discover -s experiments/error_analysis -p 'test_*.py' -v
```

The analysis streams `datasets/reference-kg-v3.nt` and uses the claims and labels in `datasets/train-data-26.txt`. It checks every recreated baseline score against `experiments/redirect_evaluation/baseline/result_train.ttl`. Reports go to `experiments/error_analysis/outputs/`. Use `--help` for alternative labeled input paths. The archived prediction files are read-only inputs.

## How the experiment works

The baseline asks whether the exact subject, predicate, and object appear together in the graph. The error report checks for missing terms, alternative objects attached to the same subject and predicate, and two-step paths through a distinct intermediate entity. Every path sample shows both actual triples. The direction columns describe how each edge is traversed from the claim's subject to its object. Forward follows the stored arrow and inverse walks against it. Paths may use one or two inverse edges. Samples are capped at five per direction, with exact path counts in separate columns.

Alias diagnostics count RDF labels and names, DBpedia redirects, `owl:sameAs`, and `skos:exactMatch`. The report also checks whether replacing one endpoint using an explicit link yields an exact triple. It runs that check on all exact misses, including the ones labeled false, to put the recoverable cases in context. A redirect or equivalent-looking name is a clue for review. Alternative objects can be valid alongside the proposed object, so their presence alone cannot refute a claim.

The path experiment considers only pairs of DBpedia ontology relationships outside the wiki-page metadata family, and keeps forward and inverse traversals distinct. Rules are specific to the claim's predicate. For example, evidence learned for `director` only applies to `director` claims. Each rule requires at least two positive training misses with distinct subjects. Its smoothed confidence is `(positive support + 1) / (total support + 2)`. It must reach 0.75 and exceed the smoothed positive rate for all training misses of the same predicate. Each claim contributes at most one vote per pattern.

The five outer folds are stratified by predicate and label for the FoKG data. The rule learner sees only each outer fold's training portion. A separate four-fold split within that portion selects a promotion threshold by balanced accuracy, the average of the true-positive and true-negative rates. A threshold must improve inner validation over exact lookup. Ties favor fewer promotions. Each labeled claim receives one outer held-out prediction. Exact matches keep score 1. Eligible rule matches can receive a lower positive ranking score, and the threshold separately determines whether that score changes the binary verdict.

The graph is a fixed snapshot built with neighborhoods of entities from both course splits. The scores measure performance on held-out **claims** within the labeled FoKG benchmark and this snapshot. An entity-disjoint evaluation with a graph built before inspecting the holdout would answer a different question about generalization. Every analysis step uses local data.

## Results on the supplied data

| Metric | Exact lookup | Exact lookup plus paths |
|---|---:|---:|
| Accuracy | 92.68% | 92.55% |
| Precision | 99.09% | 98.79% |
| Recall | 86.05% | 86.05% |
| F1 | 0.9211 | 0.9198 |
| ROC-AUC | 0.926367 | 0.926186 |
| True negatives / false positives | 382 / 3 | 381 / 4 |
| False negatives / true positives | 53 / 327 | 53 / 327 |

All 765 recreated exact scores agree with the saved baseline. The path model recovered zero misses and added one false positive. For `stmt_673`, the fact that someone attended the University of Victoria and lived in Victoria was enough to trigger the rule for the university's city. A person's residence and university location can differ. The result supports showing individual paths for review while keeping the exact-match decision.

Every missed true claim had all three terms somewhere in the graph. Twenty-eight had a different object attached to the same subject and predicate. Forty had a two-hop path that followed both stored arrows, and fifty had a path involving at least one inverse step. These groups can overlap. Twelve had a path with predicates eligible for rule learning.

The graph contains 6,301 DBpedia redirect triples. The scan found zero triples using any of the other equivalence or name properties listed above. Substituting one linked endpoint yielded exact matches for 8 of 53 missed true claims and 0 of 382 correctly rejected claims. These are exploratory counts from the labeled benchmark. They do not contribute to the path model's scores. Two inspectable candidates are `stmt_222`, where the graph stores affiliation under United College, Waterloo, and `stmt_563`, where it stores the director credit under the film identifier without the `(film)` suffix. The report retains the original redirect and the matching RDF triple in each case.

## Files and outputs

| File | What to look for |
|---|---|
| `analyze_errors.py` | Runs the experiment, verifies baseline scores, and writes reports. |
| `graph_evidence.py` | Reads RDF, checks exact triples, and extracts graph evidence. |
| `evaluate_paths.py` | Learns and scores rules with nested cross-validation. |
| `test_analysis.py` | Exercises exact matches, all four traversal patterns, aliases, and fold isolation using small fixtures. |
| `outputs/summary.json` | Input hashes, pooled metrics, confusion matrices, fold statistics, and evidence counts. Matrices use actual rows and predicted columns, with class 0 first. |
| `outputs/per_predicate.csv` | Both methods' metrics for all 11 relationships. |
| `outputs/incorrect_predictions.csv` | Every baseline error, with graph evidence and the held-out path verdict. |
| `outputs/out_of_fold_predictions.csv` | Both methods' predictions for every labeled claim, its fold, and matching rule evidence when available. |
| `outputs/fold_rules.json` | Threshold trials, chosen thresholds, and each rule's supporting label IDs in the training portion of its fold. |
