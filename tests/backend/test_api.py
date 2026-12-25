import io
import os
import httpx
import pytest
import main

TESTS_DIR = os.path.join(os.path.dirname(__file__), "..")
VALID_XLSX = os.path.join(TESTS_DIR, "test_xlsforms_valid", "valid_form_1.xlsx")
INVALID_DIR = os.path.join(TESTS_DIR, "test_xlsforms_incorrect")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORM_ID = "507f1f77bcf86cd799439011"


@pytest.mark.asyncio
async def test_validate_invalid_ext_and_valid_xlsx(client: httpx.AsyncClient):
    r = await client.post("/api/validate", files={"file": ("bad.txt", b"data", "text/plain")})
    assert r.status_code == 200 and r.json()["valid"] is False
    assert "Only .xls/.xlsx" in r.json()["message"]

    with open(VALID_XLSX, "rb") as f:
        r = await client.post("/api/validate", files={"file": ("valid_form_1.xlsx", f, XLSX_MIME)})
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is True and "sheets" in body


@pytest.mark.asyncio
@pytest.mark.parametrize("filename", sorted(f for f in os.listdir(INVALID_DIR) if f.endswith(".xlsx")))
async def test_validate_invalid_fixtures(client: httpx.AsyncClient, filename: str):
    with open(os.path.join(INVALID_DIR, filename), "rb") as f:
        r = await client.post("/api/validate", files={"file": (filename, f, XLSX_MIME)})
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is False and isinstance(body.get("errors", []), list)


@pytest.mark.asyncio
async def test_parse_errors_and_valid_xlsx(client: httpx.AsyncClient):
    r = await client.post("/api/forms/parse", data={})
    assert r.status_code == 400 and r.json()["detail"]["error_type"] == "MISSING_FILE"

    r = await client.post("/api/forms/parse", files={"file": ("bad.txt", io.BytesIO(b"x"), "text/plain")})
    assert r.status_code == 400 and r.json()["detail"]["error_type"] == "INVALID_FILE_FORMAT"

    with open(VALID_XLSX, "rb") as f:
        r = await client.post("/api/forms/parse", files={"file": ("valid_form_1.xlsx", f, XLSX_MIME)})
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list) and len(body) > 0
    for key in ("_id", "formId", "version", "language", "question"):
        assert key in body[0]


@pytest.mark.asyncio
async def test_upload_and_crud_endpoints(client: httpx.AsyncClient, monkeypatch):
    with open(VALID_XLSX, "rb") as f:
        r = await client.post("/api/upload", files=[("files", ("valid_form_1.xlsx", f, XLSX_MIME))])
    assert r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) == 1

    r = await client.get("/api/forms")
    assert r.status_code == 200 and r.json() == {"forms": [], "count": 0}
    assert (await client.get(f"/api/forms/{FORM_ID}")).status_code == 404

    async def mock_get_form(fid):
        return {"id": fid, "formId": "valid_form_1", "version": "1.0", "language": ["en"], "title": "Test"}

    monkeypatch.setattr(main.db_service, "get_form_by_id", mock_get_form)
    r = await client.get(f"/api/forms/{FORM_ID}")
    assert r.status_code == 200 and isinstance(r.json(), list)

    assert (await client.put(f"/api/forms/{FORM_ID}/update", files={"file": ("bad.txt", b"x", "text/plain")})).status_code == 400
    with open(VALID_XLSX, "rb") as f:
        r = await client.put(f"/api/forms/{FORM_ID}/update", files={"file": ("valid_form_1.xlsx", f, XLSX_MIME)})
    assert r.status_code == 200 and r.json()["form"]["formId"] == "valid_form_1"

    assert (await client.delete(f"/api/forms/{FORM_ID}")).status_code == 200
    assert (await client.delete("/api/forms")).status_code == 200

    async def mock_delete_missing(fid):
        return False

    monkeypatch.setattr(main.db_service, "delete_form", mock_delete_missing)
    assert (await client.delete(f"/api/forms/{FORM_ID}")).status_code == 404


@pytest.mark.asyncio
async def test_preview_cache_and_eviction(client: httpx.AsyncClient, monkeypatch):
    main._preview_cache_evict()
    calls = 0

    async def mock_preview(fid, offset=0, limit=100):
        nonlocal calls
        calls += 1
        return {"form": {"id": fid, "title": "Huge"}, "questions": [], "options": [],
                "questions_count": 40000, "options_count": 10000, "offset": offset, "limit": limit}

    monkeypatch.setattr(main.db_service, "get_form_preview", mock_preview, raising=False)
    r1 = await client.get(f"/api/forms/{FORM_ID}/preview?offset=0&limit=100")
    r2 = await client.get(f"/api/forms/{FORM_ID}/preview?offset=0&limit=100")
    assert r1.status_code == 200 and r2.status_code == 200 and r1.json()["questions_count"] == 40000 and calls == 1

    await client.delete(f"/api/forms/{FORM_ID}")
    assert (await client.get(f"/api/forms/{FORM_ID}/preview?offset=0&limit=100")).status_code == 200
    assert calls == 2
