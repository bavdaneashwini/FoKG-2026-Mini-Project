# Research Notes and Reproducibility

The main project uses either-direction DBpedia redirect resolution. This directory preserves experiment inputs, outputs, and provenance for academic review.

## Research record

The initial release by Ashwini Bavdane (`88dbc4f`) records that the early TransE and classifier implementation was adapted from Ankita Hegde's Fact-Checker. The early experiments reported a best cross-validation ROC-AUC of 0.5663 and a GERBIL test ROC-AUC of 0.5166. A subsequent 88-feature ensemble reported 0.5653 ROC-AUC with out-of-fold training scores. The training evaluation protocols differ. Model checkpoints from these experiments are outside this checkout. [Prior Fact-Checker repository](https://github.com/Ankita-Hegde/Fact-Checker)

The final scoring workflow uses the package requirements, FoKG 2026 course data, and frozen reference graph listed in the [project setup](../README.md#installation-and-setup).

The enrichment started from a supplied graph of 1,000,000 triples. Cached DBpedia retrieval recovered 1,361,565 distinct triples from 205 of 238 batch-direction downloads. All outgoing batches completed and 33 incoming batches failed. The deduplicated merged graph has 2,351,211 triples. The archived [input checksums](final/checksums.sha256) and [snapshot archive checksum](final/archive-checksum.sha256) identify the fixed inputs. Reconstructing the full historical enrichment requires the original graph and the historical retrieval cache.

The [two-hop experiment](error_analysis/README.md) records relation-specific nested cross-validation, missing evidence and alias diagnostics. The [redirect report](redirect_evaluation/reports/summary.json) preserves local metrics across scoring policies, predicate results, evaluation scope and entity-group diagnostics. The [candidate report](redirect_evaluation/reports/redirect_candidates.json) records the labeled training claims and their RDF proofs. The [GERBIL run record](redirect_evaluation/reports/gerbil_results.json) retains the official experiment links and verifies the selected prediction files by SHA-256. The original GERBIL screenshots are preserved in [screenshots](../screenshots).

The archived [exact training predictions](redirect_evaluation/baseline/result_train.ttl) and [exact test predictions](redirect_evaluation/baseline/result.ttl) are byte-identical to their Git blobs in the initial release. The archive uses LF line endings. Earlier Windows reports may record CRLF working-copy hashes for the same RDF.

## Reproducing the research artifacts

Follow the setup in the [project README](../README.md#installation-and-setup) first. Exact predictions are written to the ignored research output directory. Run the report generator in a clean checkout if you want to keep the recorded reports intact. It verifies exact-lookup scores against the archived predictions and refreshes the local research reports.

```cmd
.\.venv\Scripts\python.exe -B -u generate_predictions.py --strategy exact
.\.venv\Scripts\python.exe -B -u -m experiments.redirect_evaluation.run
```

For the historical relation-specific path evaluation, follow the [experiment procedure](error_analysis/README.md). Local reports use course training labels. The official test labels are held by GERBIL.

## Academic Disclosure

The team used AI assistance with coding and documentation. Follow any additional disclosure requirements specified by the course.
