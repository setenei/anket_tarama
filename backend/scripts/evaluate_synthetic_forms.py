"""Evaluate the checked-in synthetic forms with the public OMR entry point."""

import argparse
from collections import Counter
import json
import math
import platform
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version

from app.config import SAMPLE_FORMS_DIR
from app.errors import OmrError
from app.omr import analyze_image_bytes


REVIEW = {"DOUBLE_MARK", "UNCERTAIN"}


def evaluate(repeats: int) -> dict:
    labels = json.loads((SAMPLE_FORMS_DIR / "expected-results.json").read_text(encoding="utf-8"))
    for name in ("filled-perspective.png", "filled-shadow.png"):
        labels[name] = labels["filled-clean.png"]
    labels["filled-blurry.png"] = None

    counts = Counter()
    mismatches = Counter()
    cases = {}
    for name, expected in labels.items():
        data = (SAMPLE_FORMS_DIR / name).read_bytes()
        timings = []
        outcomes = []
        for _ in range(repeats):
            start = perf_counter()
            try:
                result = analyze_image_bytes(data)
                actual = {
                    str(a.questionNo): a.value if a.status == "OK" else a.status
                    for a in result.answers
                }
                outcomes.append((result.status, actual, result.reviewRequiredCount))
            except OmrError as error:
                outcomes.append((error.code, None, None))
            timings.append((perf_counter() - start) * 1000)
        if any(outcome != outcomes[0] for outcome in outcomes[1:]):
            raise RuntimeError(f"Predictions differed between runs for {name}")

        status, actual, review_count = outcomes[0]
        actual_labels = actual or {}
        case_errors = []
        for question, label in (expected or {}).items():
            observed = actual_labels.get(question, "REJECTED" if actual is None else "MISSING")
            counts["labeled_questions"] += 1
            counts["exact_matches"] += observed == label
            counts["review_tp"] += label in REVIEW and observed in REVIEW
            counts["review_fp"] += label not in REVIEW and observed in REVIEW
            counts["review_fn"] += label in REVIEW and observed not in REVIEW
            if observed != label:
                mismatches[f"{label} -> {observed}"] += 1
                case_errors.append({"question": int(question), "expected": label, "observed": observed})
        case = {
            "form_outcome": status,
            "review_count": review_count,
            "labeled_questions": len(expected) if expected is not None else 0,
            "mismatches": case_errors,
            "median_ms": round(median(timings), 1),
            "p95_ms": round(sorted(timings)[math.ceil(0.95 * len(timings)) - 1], 1),
        }
        if name == "filled-double-mark.png":
            case["question_7_observed"] = actual_labels.get("7", "REJECTED")
        cases[name] = case

    return {
        "runtime": {
            "system": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "opencv": cv2.__version__,
            "opencv_threads": cv2.getNumThreads(),
            "numpy": np.__version__,
            "pillow": pillow_version,
        },
        "repeats_per_image": repeats,
        "counts": dict(counts),
        "exact_accuracy": round(counts["exact_matches"] / counts["labeled_questions"], 4),
        "error_types": dict(mismatches),
        "cases": cases,
    }


def save_demo(result: dict, destination: Path) -> None:
    """Render two synthetic inputs beside their observed pipeline outputs."""
    canvas = Image.new("RGB", (900, 660), "#f7f9fc")
    draw = ImageDraw.Draw(canvas)
    heading = ImageFont.load_default(size=26)
    body = ImageFont.load_default(size=18)
    draw.text((30, 18), "Synthetic survey forms and observed OMR outputs", font=heading, fill="#16233b")
    for x, title, filename in (
        (30, "Clean form", "filled-clean.png"),
        (465, "Double mark in question 7", "filled-double-mark.png"),
    ):
        case = result["cases"][filename]
        with Image.open(SAMPLE_FORMS_DIR / filename) as image:
            image.thumbnail((320, 450))
            canvas.paste(image.convert("RGB"), (x, 94))
        draw.text((x, 61), title, font=body, fill="#16233b")
        draw.text((x, 557), f"Form outcome: {case['form_outcome']}", font=body, fill="#16233b")
        if "question_7_observed" in case:
            note = f"Question 7: {case['question_7_observed']}"
        else:
            note = f"Exact matches: {case['labeled_questions'] - len(case['mismatches'])}/{case['labeled_questions']}"
        draw.text((x, 587), note, font=body, fill="#16233b")
        draw.text((x, 617), f"Answers sent to review: {case['review_count']}", font=body, fill="#16233b")
    destination.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--json", type=Path, help="Write the full results to this file.")
    parser.add_argument("--demo", type=Path, help="Render two synthetic cases to a PNG.")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    result = evaluate(args.repeats)
    report = json.dumps(result, indent=2) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(report, encoding="utf-8")
    if args.demo:
        save_demo(result, args.demo)
    print(report, end="")


if __name__ == "__main__":
    main()
