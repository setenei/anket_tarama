"""Generate neutral, seeded OMR stress cases without source photographs."""

from dataclasses import dataclass
from typing import Iterator

import cv2
import numpy as np

from app.template import load_template


OPTIONS = ("NEVER", "SOMETIMES", "ALWAYS")
MARK_QUESTIONS = (3, 10, 17, 24)
WIDTH, HEIGHT = 1100, 1556
CONDITIONS = {
    "perspective": ("corner displacement (fraction)", (0.04, 0.10, 0.20)),
    "rotation": ("degrees counterclockwise", (4, 12, 90)),
    "uneven_illumination": ("left-edge darkening (fraction)", (0.18, 0.36, 0.60)),
    "shadow": ("diagonal shadow darkening (fraction)", (0.25, 0.49, 0.75)),
    "gaussian_blur": ("Gaussian sigma (pixels)", (1.5, 3.5, 6.5)),
    "motion_blur": ("horizontal kernel length (pixels)", (7, 17, 37)),
    "noise": ("Gaussian noise sigma (gray levels)", (8, 23, 50)),
    "jpeg": ("JPEG quality", (55, 24, 6)),
    "low_contrast": ("contrast retained (fraction)", (0.65, 0.32, 0.13)),
    "faint_marks": ("target ink gray level", (115, 175, 225)),
    "incomplete_marks": ("target disk fraction retained", (0.75, 0.45, 0.22)),
    "erased_marks": ("residual ink gray level", (175, 205, 230)),
    "double_marks": ("secondary ink gray level", (30, 115, 185)),
    "blank_answers": ("number of blank questions", (1, 4, 8)),
    "partial_crop": ("fraction removed from top and left", (0.04, 0.09, 0.22)),
    "mark_intensity": ("ink gray level for all marks", (35, 120, 205)),
}
MARK_CONDITIONS = {"faint_marks", "incomplete_marks", "erased_marks", "double_marks", "blank_answers", "mark_intensity"}


@dataclass
class Case:
    condition: str
    level: int
    parameter: float | int | None
    replicate: int
    labels: list[str]
    encoded: bytes


def draw_form(answers: list[str], condition: str, value: float | int | None) -> tuple[np.ndarray, list[str]]:
    """Render neutral text, guide boxes, and defined marks on the demo geometry."""
    template = load_template()
    scale = WIDTH / template["pageWidth"]
    page = np.full((HEIGHT, WIDTH), 255, dtype=np.uint8)
    labels = answers.copy()
    margin = round(template["markerMargin"] * scale)
    size = round(template["markerSize"] * scale)
    for x, y in ((margin, margin), (WIDTH - margin - size, margin),
                 (margin, HEIGHT - margin - size), (WIDTH - margin - size, HEIGHT - margin - size)):
        cv2.rectangle(page, (x, y), (x + size, y + size), 0, -1)
    cv2.putText(page, "Synthetic OMR form", (140, 128), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 2, cv2.LINE_AA)
    cv2.putText(page, "Generated marks and placeholder questions", (140, 155),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, 0, 1, cv2.LINE_AA)
    blanks = set((3, 6, 10, 13, 17, 20, 22, 24)[:int(value)]) if condition == "blank_answers" else set()
    for question, answer in zip(template["questions"], answers, strict=True):
        q = question["questionNo"]
        boxes = question["options"]
        first = boxes[OPTIONS[0]]
        cv2.putText(page, str(q), (round(first["x"] * scale) - 42, round((first["y"] + first["height"] / 2) * scale) + 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, 0, 1, cv2.LINE_AA)
        for option, box in boxes.items():
            center = (round((box["x"] + box["width"] / 2) * scale), round((box["y"] + box["height"] / 2) * scale))
            cv2.circle(page, center, 20, 0, 2, cv2.LINE_AA)
            if q in blanks:
                labels[q - 1] = "BLANK"
                continue
            targeted = q in MARK_QUESTIONS
            other = OPTIONS[(OPTIONS.index(answer) + 1) % len(OPTIONS)]
            if targeted and condition == "erased_marks" and option in {answer, other}:
                # Residue of two canceled marks has deliberately indeterminate intent.
                cv2.ellipse(page, center, (14, 14), 0, 0, 230, int(value), 2, cv2.LINE_AA)
                labels[q - 1] = "UNCERTAIN"
                continue
            if targeted and condition == "double_marks":
                labels[q - 1] = "DOUBLE_MARK"
                if option == other:
                    cv2.circle(page, center, 16, int(value), -1, cv2.LINE_AA)
            if option != answer:
                continue
            if targeted and condition == "incomplete_marks":
                cv2.ellipse(page, center, (16, 16), 0, 0, round(360 * value), 28, -1, cv2.LINE_AA)
                continue
            ink = int(value) if condition == "mark_intensity" or (targeted and condition == "faint_marks") else 25
            cv2.circle(page, center, 16, ink, -1, cv2.LINE_AA)
    return page, labels


def transform(page: np.ndarray, condition: str, value: float | int, rng: np.random.Generator) -> np.ndarray:
    """Apply one perturbation in input-image coordinates."""
    h, w = page.shape
    if condition == "perspective":
        source = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
        delta = np.float32([[w * .55, h * .40], [-w, h * .72], [-w * .24, -h * .35], [w * .82, -h * .10]])
        return cv2.warpPerspective(page, cv2.getPerspectiveTransform(source, source + value * delta), (w, h), borderValue=247)
    if condition == "rotation":
        if value == 90:
            return cv2.rotate(page, cv2.ROTATE_90_COUNTERCLOCKWISE)
        center = ((w - 1) / 2, (h - 1) / 2)
        return cv2.warpAffine(page, cv2.getRotationMatrix2D(center, value, 1), (w, h), borderValue=248)
    if condition == "gaussian_blur":
        return cv2.GaussianBlur(page, (0, 0), value)
    if condition == "motion_blur":
        return cv2.filter2D(page, -1, np.full((1, value), 1 / value, dtype=np.float32))
    if condition == "partial_crop":
        return page[round(h * value):, round(w * value):]
    if condition == "noise":
        return np.clip(page + rng.normal(0, value, page.shape), 0, 255).astype(np.uint8)
    if condition == "low_contrast":
        return np.clip(145 + (page.astype(np.float32) - 145) * value, 0, 255).astype(np.uint8)
    xx = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    if condition == "uneven_illumination":
        return (page * (1 - value * (1 - xx))).astype(np.uint8)
    if condition == "shadow":
        yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        shadow = np.clip((xx + .72 * yy - .59) / .11, 0, 1)
        return (page * (1 - value * shadow)).astype(np.uint8)
    if condition == "jpeg":
        return page  # Compression occurs when encoding the final input bytes.
    raise ValueError(f"Unknown image perturbation: {condition}")


def generate_cases(seed: int, replicates: int) -> Iterator[Case]:
    for replica in range(replicates):
        answers = np.random.default_rng(np.random.SeedSequence([seed, replica])).choice(OPTIONS, 25).tolist()
        for condition_index, (condition, (_, levels)) in enumerate({"control": ("", (None,)), **CONDITIONS}.items()):
            for level, value in enumerate(levels, 0 if condition == "control" else 1):
                image, labels = draw_form(answers, condition, value)
                if condition != "control" and condition not in MARK_CONDITIONS:
                    rng = np.random.default_rng(np.random.SeedSequence([seed, replica, condition_index]))
                    image = transform(image, condition, value, rng)
                if condition == "jpeg":
                    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, value])
                else:
                    ok, encoded = cv2.imencode(".png", image)
                if not ok:
                    raise RuntimeError(f"Image encoding failed for {condition}")
                yield Case(condition, level, value, replica + 1, labels, encoded.tobytes())
