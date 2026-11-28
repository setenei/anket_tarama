# Synthetic OMR stress evaluation

This experiment measures the unchanged classical pipeline on controlled synthetic inputs. It uses a single template geometry. The generated examples use placeholder text and algorithmically drawn marks. No photographed survey, respondent record, or organization name is used.

## Reference run and scope

The original [small fixture report](synthetic-evaluation.json) records 175/175 exact question matches on seven labeled forms, a separate blur rejection, and per-fixture median analysis times of 1.82–2.28 seconds with three repeats. A one-pass local check reproduced the 175 matches before fixture regeneration and again after the demo text was neutralized. The recorded historical timing comes from the original three-repeat run.

The stress run evaluates the same analyzer and thresholds on a different synthetic design. Its rates and latency are specific to this dataset and run. The replicates share a layout, registration marks and generation rules. A given replicate reuses the same base answers across conditions and levels. These related images cannot estimate generalization to field data or establish independent confidence intervals.

## Reproduce

Use Python 3.14.2 for the recorded stress setup. Python 3.12 is used by the backend CI smoke tests. From the repository root:

```bash
python -m venv .venv
# Linux or macOS
source .venv/bin/activate
# Windows PowerShell
# .\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-experiments.txt
cd backend
python -m scripts.evaluate_stress_cases --seed 20261128 --replicates 3 --out ../docs/stress-results
```

Evaluation is offline. The CLI pins OpenCV to one thread and runs cases sequentially. Timings vary with CPU and system load. The [JSON report](stress-results/report.json) records the OS, CPU descriptor, Python and Node versions, library versions, source dimensions, random seed, perturbation parameters and per-question predictions. Node is recorded for the project toolchain and is optional for the Python experiment.

## Case generation

Each replicate has 25 seeded reference answers. The clean control is rendered at 1100 × 1556 pixels using the published synthetic template geometry. Sixteen conditions are tested one at a time at three configured levels, yielding 49 images per replicate including its control. Noise uses a seeded NumPy generator. The rotation levels include a discrete 90° orientation that the analyzer explicitly tries, so level numbers describe the configured settings and do not imply monotonic difficulty.

| Condition | Level 1 | Level 2 | Level 3 |
| --- | ---: | ---: | ---: |
| Perspective corner displacement parameter | 0.04 | 0.10 | 0.20 |
| Counterclockwise rotation, degrees | 4 | 12 | 90 |
| Left-edge darkening fraction | 0.18 | 0.36 | 0.60 |
| Diagonal shadow darkening fraction | 0.25 | 0.49 | 0.75 |
| Gaussian blur sigma, pixels | 1.5 | 3.5 | 6.5 |
| Horizontal motion kernel, pixels | 7 | 17 | 37 |
| Gaussian noise sigma, gray levels | 8 | 23 | 50 |
| JPEG quality | 55 | 24 | 6 |
| Contrast retained | 0.65 | 0.32 | 0.13 |
| Faint marks, ink gray level | 115 | 175 | 225 |
| Incomplete marks, disk sector fraction | 0.75 | 0.45 | 0.22 |
| Erased marks, residue gray level | 175 | 205 | 230 |
| Double marks, secondary ink gray level | 30 | 115 | 185 |
| Blank question count | 1 | 4 | 8 |
| Partial crop from top and left | 0.04 | 0.09 | 0.22 |
| Intensity of all marked disks, gray level | 35 | 120 | 205 |

Gray level 0 is black and 255 is white. Four fixed questions receive each local mark perturbation. Reference labels for faint and incomplete marks preserve the generated intended answer. A double mark has two intentionally selected options. Two canceled arcs with an indeterminate intended selection receive the `UNCERTAIN` label. This is a synthetic annotation rule, and an erased real-world mark may have different semantics. Blank cases have no ink in selected questions.

## Metrics

- **Question exact accuracy** divides exact label matches by all expected questions. **Form exact accuracy** requires all 25 labels to match. A rejected image contributes zero exact decisions. An accepted form with any error is reported as an incorrect recognition.
- **Precision**, **recall** and **F1** use one-versus-rest counts for each of the six reference classes. FPR is FP/(FP+TN) and FNR is FN/(FN+TP). Rejected or missing predictions for a positive reference count as false negatives. The optional pooled review view groups double and uncertain together and can count one ambiguous class confused with the other as a detected review event.
- **Macro averaging** gives each class with positive support and a defined value equal weight. Undefined metrics are JSON `null`. Per-class support and the number of classes contributing to each macro value are recorded. FPR requires negatives, FNR requires positives, and precision requires at least one positive prediction.
- **Image rejection rate** is the fraction that raises an image or registration error. `TOO_MANY_UNCERTAIN` is a separate analyzed rescan outcome. **Manual review rate** is the fraction explicitly routed to `REVIEW_REQUIRED`. Both rates use all attempted forms.
- **Median and P95** measure encoded-byte decode and analyzer time with `perf_counter`, including rejected cases. P95 uses nearest rank. Synthetic drawing, file reads, network, UI, and plot generation are outside timing.

## Observed results

All three controls matched. Across all 147 inputs there were 3,675 reference labels.

| Metric | Observed value |
| --- | ---: |
| Question exact | 2,960/3,675 (80.54%) |
| Form exact | 96/147 (65.31%) |
| Image rejection | 6/147 (4.08%), all `IMAGE_BLURRY` |
| Accepted analysis with at least one error | 45/147 |
| Manual review routing | 8/147 (5.44%) |
| Analyzed rescan outcome | 0/147 |
| Median / nearest-rank P95 | 1,355.7 / 3,283.9 ms |
| Macro precision / recall / F1 | 59.46% / 63.02% / 53.81% |
| Macro FPR / FNR | 2.85% / 36.98% |

| Detection label | Support | TP / FP / FN | Precision | Recall | F1 | FPR | FNR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Double mark | 36 | 12 / 8 / 24 | 60.00% | 33.33% | 42.86% | 0.22% | 66.67% |
| Uncertain mark | 36 | 0 / 4 / 36 | 0.00% | 0.00% | 0.00% | 0.11% | 100.00% |
| Either review label | 72 | 12 / 12 / 60 | 50.00% | 16.67% | 25.00% | 0.33% | 83.33% |

The recorded machine used an Intel Core i3-1215U with Windows 11, Python 3.14.2 and Node.js 24.12.0. With three cases per condition and level, each plotted group P95 is the largest observed time in that group. A same-seed regeneration reproduced the encoded bytes and labels for all 147 cases.

### Where recognition failed

- **Gaussian blur.** All six renders at sigma 3.5 or 6.5 were rejected. Inspection of the first replicate measured Laplacian variances of 1.82 and 0.60, below the existing cutoff of 4. The 37-pixel motion blur passed that gate on the inspected replicate but yielded only 2/75 exact decisions across its three forms.
- **Registration and layout selection.** The 12° rotation returned 18/75 exact labels, while 90° returned 75/75. Cropping 9% or 22% from the top and left gave 25/75 and 11/75. Diagnostic replays of the first replicate at 12°, both stronger crops and the strongest motion blur selected the legacy template via page fallback. The aspect-ratio fallback can accept image bounds when fiducials are unusable, and confidence-based selection can then choose a different layout. The algorithm has explicit right-angle rotations.
- **Low contrast and weak marks.** At 13% contrast retained, the analyzer returned 72 false blanks and no exact decisions. In the inspected case it used the expected template and detected fiducials, which points to mark scoring rather than layout choice. The darkest-center and local-background density rules can classify low-contrast ink below the fixed blank threshold. All 36 intended faint marks and 36 indeterminate erased cases were classified as blank. The latter result reflects the explicit synthetic annotation rule for residual arcs.
- **Double marks.** The analyzer found all 12 double marks at the strongest secondary-ink setting. It chose a single option on all 24 double marks at the two weaker secondary-ink settings. The detector requires both observed densities to exceed its configured threshold. Independent density and geometry instrumentation would be needed to determine each borderline decision.
- **Interpretation.** The perturbation strengths describe this generator. For example, no errors occurred in the tested perspective, shadow, noise or JPEG conditions, which does not establish robustness to arbitrary examples or combinations. The analyzer, thresholds and candidate ranking were held fixed throughout.

## Output files

| Output | Contents |
| --- | --- |
| [Experiment JSON](stress-results/report.json) | Environment, configuration, per-question labels and predictions, group metrics and summary |
| [Case CSV](stress-results/cases.csv) | One row per image including disposition, exact matches and processing time |
| [Confusion matrix CSV](stress-results/confusion.csv) | Raw question-level counts with distinct columns for missing and rejected predictions |
| [Confusion matrix](stress-results/confusion.png) | Raw nonzero counts with row-normalized color |
| [Accuracy by condition](stress-results/accuracy.png) | Question and form exact accuracy plus rejection frequency by condition and level |
| [Processing time by condition](stress-results/processing-time.png) | Median and P95 per input condition and level |
| [Failure examples](stress-results/failure-cases.png) | Selected generated inputs with rejected or incorrect outcomes |
