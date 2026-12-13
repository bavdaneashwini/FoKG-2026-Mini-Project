"""Metrics shared by the batch checker and precomputed evaluation reports."""

from sklearn.metrics import roc_auc_score, roc_curve


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def evaluate(labels, predictions, scores=None, baseline=None):
    labels = list(labels)
    predictions = list(predictions)
    scores = predictions if scores is None else list(scores)
    if len(labels) != len(predictions) or len(labels) != len(scores):
        raise ValueError("Labels, decisions and scores must have the same length")
    if not set(labels) <= {0, 1} or not set(predictions) <= {0, 1}:
        raise ValueError("Evaluation requires binary labels and decisions")
    tp = sum(actual == predicted == 1 for actual, predicted in zip(labels, predictions))
    tn = sum(actual == predicted == 0 for actual, predicted in zip(labels, predictions))
    fp = sum(actual == 0 and predicted == 1 for actual, predicted in zip(labels, predictions))
    fn = sum(actual == 1 and predicted == 0 for actual, predicted in zip(labels, predictions))
    both_classes = set(labels) == {0, 1}
    result = {
        "claims": len(labels), "positives": tp + fn, "negatives": tn + fp,
        "accuracy": _ratio(tp + tn, len(labels)), "precision": _ratio(tp, tp + fp),
        "recall": _ratio(tp, tp + fn), "f1": _ratio(2 * tp, 2 * tp + fp + fn),
        "roc_auc": float(roc_auc_score(labels, scores)) if both_classes else None,
        "tn": tn, "fp": fp, "fn": fn, "tp": tp,
        "confusion_matrix": [[tn, fp], [fn, tp]], "roc": [],
    }
    if both_classes:
        fpr, tpr, _ = roc_curve(labels, scores, drop_intermediate=False)
        result["roc"] = [[float(x), float(y)] for x, y in zip(fpr, tpr)]
    if baseline is not None:
        baseline = list(baseline)
        if len(baseline) != len(labels):
            raise ValueError("Baseline and labels must have the same length")
        result["recovered"] = sum(y != old and y == new for y, old, new in zip(labels, baseline, predictions))
        result["introduced_errors"] = sum(y == old and y != new for y, old, new in zip(labels, baseline, predictions))
    return result
