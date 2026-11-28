from __future__ import annotations

from fastapi.testclient import TestClient

from app import database, main
from app.main import app


def test_invalid_upload_error_model() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/omr/analyze",
            data={"clientRequestId": "test"},
            files={"image": ("bad.txt", b"bad", "text/plain")},
        )
    assert response.status_code == 400
    assert response.json()["detail"]["error"]["code"] == "INVALID_FILE"


def test_upload_size_limit(monkeypatch) -> None:
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 16)
    with TestClient(app) as client:
        response = client.post(
            "/api/omr/analyze",
            data={"clientRequestId": "test"},
            files={"image": ("big.png", b"x" * 17, "image/png")},
        )
    assert response.status_code == 413
    assert response.json()["detail"]["error"]["code"] == "INVALID_FILE"


def test_local_form_storage_lifecycle(monkeypatch, tmp_path) -> None:
    store = tmp_path / "synthetic.sqlite3"
    monkeypatch.setattr(database, "DATABASE_PATH", store)
    with TestClient(app) as client:
        response = client.post(
            "/api/demo/forms",
            json={
                "analysisId": "demo-synthetic",
                "templateCode": "DEMO_FORM_V1",
                "formConfidence": 0.9,
                "answers": [
                    {"questionNo": 1, "value": "BLANK", "confidence": 1, "source": "AUTO", "status": "BLANK"},
                    {"questionNo": 2, "value": "ALWAYS", "confidence": 1, "source": "MANUAL", "status": "OK"},
                ],
            },
        )
        assert response.status_code == 200
        saved = response.json()
        assert (saved["blankCount"], saved["manualCount"]) == (1, 1)
        assert client.get("/api/demo/forms").json()[0]["id"] == saved["id"]
        location = f"/api/demo/forms/{saved['id']}"
        assert client.get(location).json()["answers"] == saved["answers"]
        assert client.delete(location).json() == {"deleted": True}
        assert client.get(location).status_code == 404
    store.unlink()
