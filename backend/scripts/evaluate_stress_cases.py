"""Run the unchanged OMR analyzer against a seeded, labeled synthetic stress suite."""

import argparse
from collections import Counter, defaultdict
import csv
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import shutil
from statistics import mean, median
import subprocess
from time import perf_counter

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from app.errors import OmrError
from app.omr import analyze_image_bytes
from scripts.stress_cases import CONDITIONS, HEIGHT, OPTIONS, WIDTH, generate_cases


LABELS = (*OPTIONS, "BLANK", "DOUBLE_MARK", "UNCERTAIN")
PREDICTIONS = (*LABELS, "MISSING", "REJECTED")
REVIEW = {"DOUBLE_MARK", "UNCERTAIN"}


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def classification_metrics(pairs, positive):
    tp = sum(expected in positive and predicted in positive for expected, predicted in pairs)
    fp = sum(expected not in positive and predicted in positive for expected, predicted in pairs)
    fn = sum(expected in positive and predicted not in positive for expected, predicted in pairs)
    tn = len(pairs) - tp - fp - fn
    support = tp + fn
    return {
        "support": support, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": ratio(tp, tp + fp) if support else None,
        "recall": ratio(tp, support),
        "f1": ratio(2 * tp, 2 * tp + fp + fn) if support else None,
        "false_positive_rate": ratio(fp, fp + tn),
        "false_negative_rate": ratio(fn, support),
    }


def evaluate(seed, replicates):
    rows = []
    examples = {}
    for case in generate_cases(seed, replicates):
        name = f"{case.condition}/L{case.level}/R{case.replicate}"
        started = perf_counter()
        try:
            response = analyze_image_bytes(case.encoded)
        except OmrError as exc:
            ms = (perf_counter() - started) * 1000
            predicted = ["REJECTED"] * len(case.labels)
            outcome, rejection, review = "REJECTED", exc.code, False
        else:
            ms = (perf_counter() - started) * 1000
            observed = {a.questionNo: a.value if a.status == "OK" else a.status for a in response.answers}
            predicted = [observed.get(q) or "MISSING" for q in range(1, len(case.labels) + 1)]
            outcome, rejection = response.status, None
            review = any(label in REVIEW for label in predicted)
        exact = sum(expected == actual for expected, actual in zip(case.labels, predicted, strict=True))
        row = {
            "case": name, "condition": case.condition, "level": case.level,
            "parameter": case.parameter, "replicate": case.replicate,
            "exact_questions": exact, "total_questions": len(case.labels),
            "exact_form": exact == len(case.labels), "outcome": outcome, "rejection_code": rejection,
            "manual_review_routed": outcome == "REVIEW_REQUIRED", "flagged_questions_present": review,
            "processing_ms": round(ms, 3), "expected": case.labels, "predicted": predicted,
        }
        rows.append(row)
        if not row["exact_form"]:
            key = ("rejected" if rejection else "incorrect", case.condition)
            if key not in examples or exact < examples[key][0]["exact_questions"]:
                examples[key] = (row, case.encoded)
    return rows, examples


def summarize(rows):
    pairs = [(expected, actual) for row in rows for expected, actual in zip(row["expected"], row["predicted"], strict=True)]
    times = sorted(row["processing_ms"] for row in rows)
    errors = Counter(row["rejection_code"] for row in rows if row["rejection_code"])
    rejected = sum(errors.values())
    per_class = {label: classification_metrics(pairs, {label}) for label in LABELS}
    macro = {}
    for metric in ("precision", "recall", "f1", "false_positive_rate", "false_negative_rate"):
        values = [item[metric] for item in per_class.values() if item["support"] and item[metric] is not None]
        macro[metric] = mean(values) if values else None
        macro[f"{metric}_classes"] = len(values)
    return {
        "forms": len(rows), "questions": len(pairs),
        "exact_questions": sum(row["exact_questions"] for row in rows),
        "exact_forms": sum(row["exact_form"] for row in rows),
        "question_accuracy": ratio(sum(row["exact_questions"] for row in rows), len(pairs)),
        "form_accuracy": ratio(sum(row["exact_form"] for row in rows), len(rows)),
        "rejections": rejected, "rejection_rate": ratio(rejected, len(rows)), "rejection_codes": dict(errors),
        "accepted_incorrect": sum(not row["exact_form"] and not row["rejection_code"] for row in rows),
        "manual_review_rate": ratio(sum(row["manual_review_routed"] for row in rows), len(rows)),
        "too_many_uncertain_rate": ratio(sum(row["outcome"] == "TOO_MANY_UNCERTAIN" for row in rows), len(rows)),
        "latency_median_ms": median(times), "latency_p95_ms": times[math.ceil(0.95 * len(times)) - 1],
        "macro": macro, "per_class": per_class,
        "any_review": classification_metrics(pairs, REVIEW),
        "confusion": {
            expected: {actual: count for actual, count in Counter(p for e, p in pairs if e == expected).items()}
            for expected in LABELS
        },
    }


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def plot_conditions(path, groups, timing):
    fig, axes = plt.subplots(4, 4, figsize=(13, 10), sharex=True, sharey=not timing, layout="constrained")
    for ax, condition in zip(axes.flat, CONDITIONS, strict=True):
        levels = [groups[(condition, level)] for level in range(1, 4)]
        if timing:
            ax.plot((1, 2, 3), [item["latency_median_ms"] for item in levels], "o-", label="Median")
            ax.plot((1, 2, 3), [item["latency_p95_ms"] for item in levels], "s--", label="P95")
            ax.set_ylim(bottom=0)
        else:
            ax.plot((1, 2, 3), [item["question_accuracy"] for item in levels], "o-", label="Question exact")
            ax.plot((1, 2, 3), [item["form_accuracy"] for item in levels], "s--", label="Form exact")
            ax.plot((1, 2, 3), [item["rejection_rate"] for item in levels], "x:", color="#b33d2e", label="Rejected")
            ax.set_ylim(-0.05, 1.05)
        ax.set_title(condition.replace("_", " "))
        ax.set_xticks((1, 2, 3))
        ax.grid(alpha=.25)
    axes[0, 0].legend(fontsize=7, loc="best")
    fig.suptitle("Analysis time by condition (ms)" if timing else "Exact accuracy and rejection by condition")
    fig.supxlabel("Configured level (parameters in the experiment specification)")
    fig.savefig(path, dpi=145)
    plt.close(fig)


def plot_confusion(path, summary):
    counts = np.array([[summary["confusion"][actual].get(predicted, 0) for predicted in PREDICTIONS] for actual in LABELS])
    fractions = counts / np.maximum(counts.sum(axis=1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(11, 6), layout="constrained")
    color = ax.imshow(fractions, cmap="Blues", vmin=0, vmax=1)
    for i, row in enumerate(counts):
        for j, count in enumerate(row):
            if count:
                ax.text(j, i, str(count), ha="center", va="center", color="white" if fractions[i, j] > .55 else "black")
    ax.set_xticks(range(len(PREDICTIONS)), PREDICTIONS, rotation=35, ha="right")
    ax.set_yticks(range(len(LABELS)), LABELS)
    ax.set(xlabel="Predicted outcome", ylabel="Synthetic reference label", title="Question confusion matrix")
    fig.colorbar(color, ax=ax, label="Fraction of each reference class")
    fig.savefig(path, dpi=145)
    plt.close(fig)


def plot_failures(path, examples):
    chosen = []
    for kind in ("rejected", "incorrect"):
        chosen.extend([item for (category, _), item in examples.items() if category == kind][:3])
    if not chosen:
        return
    fig, axes = plt.subplots(1, len(chosen), figsize=(max(5, 2.65 * len(chosen)), 4.5), squeeze=False, layout="constrained")
    for ax, (row, encoded) in zip(axes.flat, chosen, strict=True):
        image = cv2.imdecode(np.frombuffer(encoded, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        ax.imshow(image, cmap="gray", vmin=0, vmax=255)
        label = row["rejection_code"] or f"{row['exact_questions']}/{row['total_questions']} exact"
        ax.set_title(f"{row['case']}\n{label}", fontsize=9)
        ax.axis("off")
    fig.suptitle("Selected synthetic rejections and recognition errors")
    fig.savefig(path, dpi=140)
    plt.close(fig)


def runtime():
    node = subprocess.run(["node", "--version"], capture_output=True, text=True, check=False).stdout.strip() if shutil.which("node") else None
    return {
        "os": platform.platform(), "cpu": platform.processor() or platform.machine(),
        "opencv_threads": cv2.getNumThreads(),
        "python": platform.python_version(), "node": node,
        "packages": {name: version(name) for name in ("opencv-python-headless", "numpy", "pillow", "fastapi", "matplotlib")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("../docs/stress-results"))
    parser.add_argument("--seed", type=int, default=20261128)
    parser.add_argument("--replicates", type=int, default=3)
    args = parser.parse_args()
    if args.replicates < 1 or args.seed < 0:
        parser.error("replicates must be positive and seed must be nonnegative")
    cv2.setNumThreads(1)
    args.out.mkdir(parents=True, exist_ok=True)
    rows, examples = evaluate(args.seed, args.replicates)
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["condition"], row["level"])].append(row)
    groups = {key: summarize(value) for key, value in grouped.items()}
    summary = summarize(rows)
    report = {
        "seed": args.seed, "replicates": args.replicates, "source_dimensions": [WIDTH, HEIGHT],
        "conditions": {name: {"unit": unit, "levels": levels} for name, (unit, levels) in CONDITIONS.items()},
        "runtime": runtime(), "summary": summary,
        "groups": {f"{condition}/L{level}": item for (condition, level), item in groups.items()},
        "cases": rows,
    }
    (args.out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    fields = [name for name in rows[0] if name not in ("expected", "predicted")]
    write_csv(args.out / "cases.csv", rows, fields)
    write_csv(args.out / "confusion.csv",
              [{"expected": label, **{p: summary["confusion"][label].get(p, 0) for p in PREDICTIONS}} for label in LABELS],
              ["expected", *PREDICTIONS])
    plot_confusion(args.out / "confusion.png", summary)
    plot_conditions(args.out / "accuracy.png", groups, timing=False)
    plot_conditions(args.out / "processing-time.png", groups, timing=True)
    plot_failures(args.out / "failure-cases.png", examples)
    print(json.dumps({key: value for key, value in summary.items() if key not in ("confusion", "per_class")}, indent=2))


if __name__ == "__main__":
    main()
