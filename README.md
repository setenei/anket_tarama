# Paper Survey Optical Mark Recognition

## Project Overview

This student-developed research prototype digitizes single-page paper surveys from browser camera captures or uploaded images. It reads 25 questions with three predefined response options each, flags ambiguous marks for manual review, and saves confirmed answers to a local SQLite database. A Turkish-language web interface supports capture, review, and browsing saved forms.

The prototype supports the generated `DEMO_FORM_V1` and the Kızılay survey layout `KR_SURVEY_V1`. The generated demo form is sufficient to try the application.

## Research Motivation

Photographs of paper surveys introduce variability in lighting, perspective, focus, and marking style. This prototype provides a concrete way to study which image-processing heuristics make fixed-layout survey transcription practical and when a system should defer a decision to a reviewer. The manual review workflow makes the trade-off between automatic decisions and review effort observable.

## Technical Methodology

The method uses deterministic image processing and template coordinates. Both templates define a 2,480 × 3,508 pixel page and 75 answer regions. The demo geometry is stored in JSON. The Kızılay layout uses measured answer coordinates defined in Python.

For each response region, the reader estimates the local background from the median darkness of an annulus around the bubble. It subtracts this baseline from the center darkness and scales by the remaining intensity range. The mark score weights the fraction of center pixels above a normalized darkness of 0.10 by 0.55 and the mean of the darkest 20% of center pixels by 0.45.

The reader ranks the three option scores and applies these decisions in order.

| Decision | Default rule |
| --- | --- |
| `DOUBLE_MARK` | At least two scores are at or above 0.34. |
| `BLANK` | The highest score is below 0.23. |
| `UNCERTAIN` | The highest score is below 0.25, or its lead over the runner-up is below 0.07. |
| `OK` | The highest-scoring option passes the preceding checks. |

The form score averages per-answer confidence after multiplying each value by its status weight. The weights are 1.0 for accepted answers, 0.9 for blanks, 0.5 for uncertain marks, and 0.35 for double marks. Candidate selection uses this score first and favors fewer unresolved answers when scores tie. Confidence values are heuristic scores with no probability calibration.

## Image Processing Pipeline

```mermaid
flowchart TD
    A["Image bytes from camera, upload, or demo fixture"] --> B["Check size, decode with Pillow, and apply EXIF orientation"]
    B --> C["Check mean grayscale brightness and Laplacian variance"]
    B -->|Invalid image| X["Return processing error"]
    C -->|Too dark or blurry| X
    C -->|Pass| D["Evaluate four right-angle orientations against both templates"]
    D --> E["Find square-like contours with Otsu and adaptive masks"]
    E -->|Valid marker quadrilateral| G["Warp marker centers to template coordinates"]
    E -->|Markers unavailable| F["Try image bounds by aspect ratio, then a four-corner page contour"]
    F -->|Page found| H["Warp page corners to the template boundary"]
    F -->|Page unavailable| R["Discard this candidate"]
    G --> I["Score bubble darkness and classify answers"]
    H --> I
    I --> J{"Kızılay template?"}
    J -->|Yes| K["Compare base reading with fixed right-column offsets"]
    J -->|No| L["Keep candidate and its answer scores"]
    K --> L
    L --> M{"Any usable candidates?"}
    R --> M
    M -->|No| X
    M -->|Yes| N["Choose highest heuristic confidence, then fewest unresolved answers"]
    N --> O["Return answers, review state, and processing timings"]
```

Images with mean grayscale brightness below 55 or Laplacian variance below 4 are rejected before registration. Marker detection uses external contours from inverted Otsu and Gaussian-adaptive threshold masks and their morphologically closed variants. It filters contours by area, aspect ratio, and fill, then deduplicates nearby centers. It tries extreme points, combinations from corner regions, and a relaxed extreme-point fallback in order. The page fallback first checks whether the image bounds have a compatible aspect ratio. Otherwise, it looks for a large quadrilateral contour.

For `KR_SURVEY_V1`, the code also tests a fixed set of offsets for right-column questions 14–25 and keeps that reading if its score is higher. The API assigns `OK` when no marks need review, `REVIEW_REQUIRED` for one through four unresolved answers by default, and `TOO_MANY_UNCERTAIN` above that limit. The frontend has its own four-answer review limit and asks the user to confirm blanks before saving.

## System Architecture

| Location | Responsibility |
| --- | --- |
| [`frontend/app/`](frontend/app/) | Mobile-oriented scanner, manual review, and saved-form history. |
| [`frontend/next.config.ts`](frontend/next.config.ts) | Rewrites browser requests from `/api` to the FastAPI server. |
| [`backend/app/main.py`](backend/app/main.py) | Upload validation, analysis route, demo assets, and saved-form API. |
| [`backend/app/omr.py`](backend/app/omr.py) and [`backend/app/template.py`](backend/app/template.py) | Image registration, bubble scoring, decisions, and template geometry. |
| [`backend/app/database.py`](backend/app/database.py) | SQLite persistence for confirmed answers, scores, counts, and timestamps. |
| `sample-forms/` | Generated demo assets and legacy survey fixtures used by regression tests. |

The analysis route does not archive source images. Saving a form is a separate API request. The browser stores the scan count and recent answer sequences in local storage for its duplicate warning.

| Method and route | Purpose |
| --- | --- |
| `POST /api/omr/analyze` | Send multipart fields `image` and `clientRequestId` to analyze a capture. |
| `POST /api/demo/forms` | Save the confirmed answers. |
| `GET /api/demo/forms` | List saved form summaries. |
| `GET /api/demo/forms/{formId}` | Retrieve a saved form with answers. |
| `DELETE /api/demo/forms/{formId}` | Delete a saved demo record. |
| `GET /api/demo/sample-forms/{filename}` | Retrieve an allowlisted synthetic demo image. |

## Technologies

- **Image processing** uses OpenCV, NumPy, and Pillow.
- **Backend** uses Python, FastAPI, Pydantic, Uvicorn, and SQLite.
- **Frontend** uses Next.js App Router, React, and TypeScript. Browser APIs provide camera access and canvas capture.
- **Testing** uses pytest, FastAPI TestClient, Vitest, and Testing Library.
- **Containers** use Docker Compose with Python 3.12 and Node.js 24 base images.

## Installation and Usage

Run the prototype in a trusted development environment with synthetic data. The Compose configuration publishes both service ports.

### Docker Compose

Run the following command from the repository root.

```bash
docker compose up --build
```

Open the [scanner](http://localhost:3000) or the [FastAPI documentation](http://localhost:8000/docs).

### Local development

Use Python 3.12 and Node.js 24 to match the container runtimes. Start the backend in a PowerShell terminal on Windows.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

On macOS and Linux, use `.venv/bin/python` for the last two commands. Start the frontend in a second terminal.

```bash
cd frontend
npm ci
npm run dev -- --hostname localhost
```

Open the scanner at `http://localhost:3000`. Select a generated image under **Demo Görseller**, upload a form, or allow camera access on `localhost` or an HTTPS site. For a paper capture, print [the generated blank PDF](sample-forms/blank-form.pdf) on A4 at 100% scale and keep the corner markers visible.

The frontend proxy uses `SERVER_API_BASE_URL` when set, then `NEXT_PUBLIC_API_BASE_URL`, then `http://localhost:8000`. Set the first variable in `frontend/.env.local` when the backend runs at a different address. The backend reads its process environment. [`backend/.env.example`](backend/.env.example) lists supported settings, including the upload limit, database path, and optional threshold overrides. [`backend/app/config.py`](backend/app/config.py) defines runtime defaults.

## Testing and Evaluation

Run the existing suites from the corresponding directories after installing dependencies.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

On macOS and Linux, use `.venv/bin/python -m pytest -q`. Run the frontend suite from the repository root.

```bash
cd frontend
npm test
```

Backend tests cover selected answer and status assertions, faint pencil and synthetic marks, rotated JPEGs, full-page fallback, invalid uploads, and application-managed image artifacts. The legacy survey photographs are required by several tests. Frontend tests use mocked camera and API responses to cover capture state, review, errors, submission, and cancellation of stale analysis requests.

The [fixture generator](backend/scripts/generate_sample_forms.py) produces the blank form, eight synthetic variations, and [expected results](sample-forms/expected-results.json). Run `python -m scripts.generate_sample_forms` from `backend/` using the virtual environment’s Python to regenerate the demo template and its fixtures. The regression suite uses selected fixtures and assertions. The blank-confirmation frontend test is currently marked as skipped. The repository contains no independent benchmark or measured population-level recognition accuracy.

The generated demo assets are the intended materials for portfolio demonstrations. The legacy photographs include completed forms, and at least one image contains capture metadata. Confirm provenance and permission, and review image content and metadata, before redistributing them.

## Known Limitations

- Both layouts require fixed coordinates. Cropping, page curvature, uneven lighting, unusual marks, and poor alignment can affect the result. The Kızılay offset table models a fixed correction and is specific to that layout.
- Confidence is heuristic. Blank responses and similar score patterns can reduce the reliability of candidate ranking and duplicate warnings.
- The browser capture check is lightweight, and camera access depends on browser permissions and secure-context rules.
- The SQLite store and its read, write, and delete endpoints are designed for local demos and have no authentication. Use synthetic data and keep the services on a trusted machine or network.
- The upload byte limit is checked after the request is read. Resource limits and retention would need further validation before a deployment that processes third-party forms.

## Future Research Directions

- Assemble a consented or synthetic benchmark with labeled answers and separate calibration and evaluation sets. Vary capture device, lighting, perspective, blur, and mark style independently where possible.
- Compare the existing registration and background-normalization stages with simpler baselines. Report per-question error, form-level exact match, manual review rate, and latency.
- Study threshold sensitivity and the relation between review workload and errors on automatically accepted answers. Evaluate whether the existing scores can support calibrated abstention.
- Evaluate layout-independent alignment or page dewarping while retaining the coordinate-based reader as a baseline.
