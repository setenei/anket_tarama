# Optical Mark Recognition

## 1. Project Overview

This repository contains a local survey digitization demo related to my internship experience at Turkish Red Crescent (Türk Kızılay). The application converts a photograph of a supported paper form into 25 structured answers, refers ambiguous marks for review, and lets the operator save the reviewed answers.

This document describes the public implementation and its generated examples. The repository includes a synthetic demo template and a second, legacy survey layout. The internship setting provides project context. The measurements below use generated forms from this repository.

## 2. Research Motivation

Digitizing paper surveys from photographs requires spatial registration and mark interpretation under changes in viewpoint, lighting, and handwriting. The implementation makes each decision inspectable and gives the operator control over ambiguous cases. It provides a classical image processing baseline for evaluating the kinds of errors that a future method would need to reduce.

## 3. Technical Methodology

The implementation is in [`backend/app/omr.py`](backend/app/omr.py). Default thresholds are in [`config.py`](backend/app/config.py), and known layouts are defined in [`template.py`](backend/app/template.py) and the [synthetic template JSON](backend/templates/demo_form_v1.json).

| Stage | Implemented method |
| --- | --- |
| Decode and quality gate | Pillow applies EXIF orientation and converts the image to RGB. OpenCV computes grayscale mean and variance of the Laplacian. Defaults reject mean intensity below 55 or Laplacian variance below 4. |
| Marker segmentation | The grayscale marker path applies a 5 × 5 Gaussian blur, then uses both inverse global Otsu thresholding and inverse Gaussian-weighted adaptive thresholding with a 51-pixel window and offset 9. Otsu selects a threshold by maximizing between-class variance. Adaptive thresholding measures each region relative to its local neighborhood. |
| Morphology and contours | One iteration of 3 × 3 morphological closing (dilation followed by erosion) augments each original marker mask. The code extracts external contours, filters by area, bounding-box aspect and fill ratio, merges nearby centers, and ranks candidate quadrilaterals using geometry. The page fallback uses the image bounds for a page-like crop or tests large contour polygons for four corners. |
| Perspective correction | Four ordered point correspondences determine a projective homography, with `(u,v,1) ∝ H(x,y,1)` in homogeneous coordinates. OpenCV estimates the matrix and resamples the image onto the 2480 × 3508 template plane. Correspondences come from fiducial centers or page corners. |
| Mark density | For each bubble, the code compares the central disk with the median darkness of an outer annulus. It normalizes the difference against the remaining darkness range and clips it to [0, 1]. The final density is 0.55 × the fraction of normalized pixels above 0.10 plus 0.45 × the mean of the darkest 20%. |
| Decisions and confidence | Defaults classify two or more options at density ≥ 0.34 as a double mark and a top density below 0.23 as blank. The remaining marks are uncertain if the top density is below 0.25 or the leading margin is below 0.07. Per-answer confidence uses status-specific formulas. Form confidence averages each answer score multiplied by a status weight of 1.00 for accepted marks, 0.90 for blanks, 0.50 for uncertain marks, and 0.35 for double marks. These are heuristic scores. |

The analyzer compares four right-angle orientations across the supported templates. It selects the result with the highest form confidence, with fewer unresolved answers as a tie-breaker. The legacy layout also tries predefined offsets for its right column. The algorithm uses fixed templates and classical image processing.

## 4. Image Processing Pipeline

```mermaid
flowchart TD
    A["Image bytes"] --> B["Decode and apply EXIF orientation"]
    B --> C{"Brightness and sharpness acceptable?"}
    C -->|No| D["Return a quality error"]
    C -->|Yes| E["Test right-angle rotations and known templates"]
    E --> F["Threshold, close, and analyze marker contours"]
    F --> G{"Marker geometry found?"}
    G -->|Yes| H["Use ordered marker centers"]
    G -->|No| I["Try page bounds or contour corners"]
    H --> J["Compute homography and warp"]
    I -->|Corners found| J
    I -->|No corners| K["Discard candidate"]
    J --> L["Score template bubble regions"]
    L --> M["Assign marks, blanks, or review statuses"]
    M --> N["Rank readings and return best surviving result"]
```

If no candidate survives, the analyzer returns a marker-detection error. More than four unresolved answers triggers a rescan prompt with the default settings.

## 5. System Architecture

```mermaid
flowchart LR
    User["Browser operator"]
    UI["React scanner, review, and history"]
    Proxy["Next.js API rewrite"]
    API["FastAPI"]
    OMR["OpenCV and template-based recognition"]
    Fixtures["Allowlisted synthetic demo images"]
    DB["SQLite reviewed answer records"]

    User <--> UI
    UI <--> Proxy
    Proxy <--> API
    API -->|Analyze uploaded bytes| OMR
    API -->|Serve demo samples| Fixtures
    API <-->|Save, list, read, delete| DB
```

The [browser interface](frontend/app/page.tsx) accepts camera captures, file uploads, and demo images. It displays unresolved marks for manual correction, prompts on blanks, and uses a browser-local answer similarity check for possible duplicates. The [API](backend/app/main.py) analyzes uploads and exposes separate form storage routes. The [SQLite store](backend/app/database.py) persists answer records and metadata. The application does not save uploaded image files as form records.

## 6. Demonstration

![Two generated input forms with their observed OMR outcomes. The clean form matched all 25 labels. The second form surfaced a double mark in question 7.](docs/synthetic-results.png)

The image compares two generated fixtures and their observed outputs. The clean form returned `OK`. The double-mark form returned `REVIEW_REQUIRED` and identified question 7 as a double mark.

## 7. Technologies

Python, OpenCV, NumPy, Pillow, FastAPI, Pydantic, SQLite, Next.js, React, TypeScript, pytest, Vitest, and Docker Compose.

## 8. Installation and Usage

For local development, use Python 3.12 and Node.js 24, matching the CI configuration. From the repository root:

```bash
python -m venv .venv
# On Linux or macOS
source .venv/bin/activate
# On Windows PowerShell, use .\.venv\Scripts\Activate.ps1 instead.
python -m pip install -r backend/requirements.txt
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the frontend from the repository root.

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000` and choose a built-in sample or upload a photo of a supported layout. Review any flagged answers and confirm blanks before saving. A camera requires a browser secure context and permission. The API description is available at `http://localhost:8000/docs`.

Docker Compose is an alternative for local development. Run `docker compose up --build` from the repository root. The Compose configuration publishes ports 3000 and 8000, so use it on a trusted development host with synthetic data. `SERVER_API_BASE_URL` controls the Next.js rewrite destination. The example environment files document the supported configuration keys. Set backend environment variables in the shell or container when overriding defaults.

## 9. Experimental Evaluation

The original [fixture report](docs/synthetic-evaluation.json) recorded **175/175** question matches across seven labeled synthetic forms, with per-image medians of 1.82–2.28 s. A separate blurred input was rejected.

The [seeded stress evaluation](docs/EXPERIMENTS.md) covers 147 synthetic inputs with three configured levels per condition. With rejections included, it recorded **80.54% question exact accuracy** and **65.31% form exact accuracy**. Six inputs were rejected and 45 analyzed forms contained errors. The experiment notes include metric definitions, reconstruction commands, confusion counts, severity plots, runtimes, and failure examples. Both studies are synthetic.

## 10. Testing

| Scope | Command |
| --- | --- |
| Backend and API | From `backend/`, run `python -m pytest -q`. |
| Frontend regression suite | From `frontend/`, run `npm ci` and `npm test`. |
| Frontend production build | From `frontend/`, run `npm run build`. |

The backend suite uses synthetic fixtures for mark recognition, EXIF and pixel rotation, fallback registration, quality and upload errors, and form storage. The frontend suite mocks the API and browser interfaces. The verified Windows run passed 22 backend and 11 frontend tests, and the production build passed. CI runs both suites and the frontend build.

## 11. Known Limitations

- Recognition depends on fixed layouts and hand-tuned thresholds. Large crops, severe shadows, clutter, local page curvature, and small or faint marks can cause rejection or incorrect registration.
- Whole-image brightness and sharpness gates cannot locate local blur or dark regions. The page-bounds fallback can accept a crop with a similar aspect ratio even if it is poorly aligned.
- Review scores are uncalibrated. The original fixture series has one double mark. The stress suite adds operational labels for generated double and canceled marks on one shared layout.
- The local demo has unauthenticated form history and deletion routes. It has no multi-user isolation. The browser keeps up to 20 answer sequences in local storage for the duplicate check. Use synthetic data and keep real survey images, local records, and logs out of the demo and its documentation.
- The upload handler caps bytes read by the application after multipart parsing. Production deployment would require independent request and resource limits.

## 12. Future Research Directions

A separate proposal defines a hybrid deep learning research direction. The methodology and proposal are prepared. Experiments are pending. Planned work includes a consented held-out image set, a comparison with the classical baseline, and reporting the relationship between review rate, error rate, and runtime across capture conditions.
