"""Fit relation-specific path rules and make held-out predictions."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import mean, stdev

from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support, roc_auc_score
from sklearn.model_selection import StratifiedKFold

from graph_evidence import Claim, Pattern

SEED = 2026
OUTER_FOLDS = 5
INNER_FOLDS = 4
MIN_POSITIVE_SUBJECTS = 2
MIN_RULE_CONFIDENCE = 0.75
# Larger cutoffs and then the unchanged baseline win ties.
PROMOTION_THRESHOLDS = (0.95, 0.90, 0.85, 0.80, 0.75)


@dataclass(frozen=True)
class Example:
    claim: Claim
    exact: bool
    patterns: frozenset[Pattern]


@dataclass(frozen=True)
class Rule:
    target: str
    pattern: Pattern
    confidence: float
    positive_ids: tuple[str, ...]
    negative_ids: tuple[str, ...]


@dataclass(frozen=True)
class Prediction:
    score: float
    rule: Rule | None


@dataclass(frozen=True)
class Fold:
    number: int
    fit: tuple[int, ...]
    validation: tuple[int, ...]
    stratification: str
    threshold: float | None
    threshold_trials: tuple[dict, ...]
    rules: tuple[Rule, ...]


def split_examples(examples: list[Example], count: int, seed: int):
    labels = [example.claim.label for example in examples]
    if set(labels) != {0, 1} or min(Counter(labels).values()) < count:
        raise ValueError(f"{count}-fold stratification needs at least {count} claims of each label")
    strata = [f"{example.claim.predicate}|{example.claim.label}" for example in examples]
    if min(Counter(strata).values()) >= count:
        mode = "predicate and label"
    else:
        strata, mode = labels, "label"
    splitter = StratifiedKFold(n_splits=count, shuffle=True, random_state=seed)
    for fit, validation in splitter.split(examples, strata):
        yield fit, validation, mode


def fit_rules(examples: list[Example]) -> dict[tuple[str, Pattern], Rule]:
    """Count each pattern once per exact miss, using this fit partition alone."""
    support = defaultdict(list)
    miss_labels = defaultdict(Counter)
    for example in examples:
        if example.exact:
            continue
        claim = example.claim
        miss_labels[claim.predicate][claim.label] += 1
        for pattern in example.patterns:
            support[claim.predicate, pattern].append(claim)

    rules = {}
    for (target, pattern), claims in sorted(support.items()):
        positives = [claim for claim in claims if claim.label == 1]
        if len({claim.subject for claim in positives}) < MIN_POSITIVE_SUBJECTS:
            continue
        confidence = (len(positives) + 1) / (len(claims) + 2)
        prior = (miss_labels[target][1] + 1) / (miss_labels[target].total() + 2)
        if confidence < MIN_RULE_CONFIDENCE or confidence <= prior:
            continue
        rules[target, pattern] = Rule(
            target, pattern, confidence,
            tuple(sorted(claim.statement_id for claim in positives)),
            tuple(sorted(claim.statement_id for claim in claims if claim.label == 0)),
        )
    return rules


def rank(example: Example, rules: dict[tuple[str, Pattern], Rule]) -> Prediction:
    if example.exact:
        return Prediction(1.0, None)
    applicable = (
        rules[example.claim.predicate, pattern]
        for pattern in example.patterns
        if (example.claim.predicate, pattern) in rules
    )
    best = min(applicable, key=lambda rule: (-rule.confidence, rule.pattern), default=None)
    return Prediction(best.confidence if best else 0.0, best)


def predict_class(example: Example, prediction: Prediction, threshold: float | None) -> int:
    return int(example.exact or (threshold is not None and prediction.score >= threshold))


def select_threshold(examples: list[Example], seed: int) -> tuple[float | None, tuple[dict, ...]]:
    scores = [0.0] * len(examples)
    for fit, validation, _ in split_examples(examples, INNER_FOLDS, seed):
        rules = fit_rules([examples[i] for i in fit])
        for i in validation:
            scores[i] = rank(examples[i], rules).score

    n_positive = sum(example.claim.label for example in examples)
    n_negative = len(examples) - n_positive
    trials = []
    chosen, best_gain = None, 0.0
    for threshold in PROMOTION_THRESHOLDS:
        added = Counter(
            example.claim.label for example, score in zip(examples, scores)
            if not example.exact and score >= threshold
        )
        gain = (added[1] / n_positive - added[0] / n_negative) / 2
        trials.append({
            "threshold": threshold, "added_tp": added[1], "added_fp": added[0],
            "balanced_accuracy_gain": gain,
        })
        if gain > best_gain + 1e-12:
            chosen, best_gain = threshold, gain
    return chosen, tuple(trials)


def cross_validate(examples: list[Example]) -> tuple[list[Prediction], list[int], list[Fold]]:
    predictions = {}
    classes = {}
    folds = []
    for number, (fit, validation, mode) in enumerate(split_examples(examples, OUTER_FOLDS, SEED), start=1):
        training = [examples[i] for i in fit]
        threshold, trials = select_threshold(training, SEED + number)
        rules = fit_rules(training)
        for i in validation:
            predictions[i] = rank(examples[i], rules)
            classes[i] = predict_class(examples[i], predictions[i], threshold)
        folds.append(Fold(number, tuple(map(int, fit)), tuple(map(int, validation)), mode, threshold, trials, tuple(rules.values())))
    return [predictions[i] for i in range(len(examples))], [classes[i] for i in range(len(examples))], folds


def metrics(labels, classes, scores) -> dict:
    tn, fp, fn, tp = map(int, confusion_matrix(labels, classes, labels=[0, 1]).ravel())
    precision, recall, f1, _ = precision_recall_fscore_support(labels, classes, average="binary", zero_division=0)
    return {
        "claims": len(labels), "accuracy": float(accuracy_score(labels, classes)),
        "precision": float(precision), "recall": float(recall), "f1": float(f1),
        "roc_auc": float(roc_auc_score(labels, scores)) if len(set(labels)) == 2 else None,
        "tn": tn, "fp": fp, "fn": fn, "tp": tp,
        "confusion_matrix": [[tn, fp], [fn, tp]],
    }


def fold_statistics(fold_metrics: list[dict]) -> dict:
    statistics = {}
    for key in ("accuracy", "precision", "recall", "f1", "roc_auc"):
        values = [row[key] for row in fold_metrics if row[key] is not None]
        statistics[key] = {"mean": mean(values), "sample_std": stdev(values)}
    return statistics
