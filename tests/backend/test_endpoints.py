import os
import pytest
import httpx
import main

@pytest.mark.asyncio
async def test_upload_valid_file(client: httpx.AsyncClient):
    """Test POST /api/upload with a valid Excel file"""
    test_file_path = os.path.join(os.path.dirname(__file__), '..', 'test_xlsforms_valid', 'valid_form_1.xlsx')
    if not os.path.exists(test_file_path):
        pytest.skip("Test Excel file not found")

    with open(test_file_path, 'rb') as f:
        files = [('files', ('valid_form_1.xlsx', f, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'))]
        resp = await client.post('/api/upload', files=files)

    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    assert len(body) == 1
    # ParsedForm has 'id', 'title', 'version', 'groups' fields
    assert 'id' in body[0] or 'error' in body[0]


@pytest.mark.asyncio
async def test_delete_form_success(client: httpx.AsyncClient):
    """Test DELETE /api/forms/<id> successfully deletes form"""
    resp = await client.delete('/api/forms/507f1f77bcf86cd799439011')
    assert resp.status_code == 200
    assert resp.json() == {"message": "Form deleted successfully"}


@pytest.mark.asyncio
async def test_delete_form_not_found(client: httpx.AsyncClient, monkeypatch):
    """Test DELETE /api/forms/<id> when form is not found"""
    async def mock_delete_form_false(form_id):
        return False
        
    monkeypatch.setattr(main.db_service, 'delete_form', mock_delete_form_false)
    resp = await client.delete('/api/forms/507f1f77bcf86cd799439011')
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_all_forms(client: httpx.AsyncClient):
    """Test DELETE /api/forms successfully deletes all forms"""
    resp = await client.delete('/api/forms')
    assert resp.status_code == 200
    assert resp.json() == {"message": "All forms deleted successfully"}


@pytest.mark.asyncio
async def test_get_form_by_id_found(client: httpx.AsyncClient, monkeypatch):
    """Test GET /api/forms/<id> when form is found"""
    form_id = '507f1f77bcf86cd799439011'
    async def mock_get_form_by_id(fid):
        return {"id": fid, "formId": "test_form", "version": "1.0", "language": ["en"], "title": "Test Form"}
        
    monkeypatch.setattr(main.db_service, 'get_form_by_id', mock_get_form_by_id)
    resp = await client.get(f'/api/forms/{form_id}')
    assert resp.status_code == 200
    # Returns the JSON representation format
    body = resp.json()
    assert isinstance(body, list)


@pytest.mark.asyncio
async def test_update_form_invalid_ext(client: httpx.AsyncClient):
    """Test PUT /api/forms/<id>/update with invalid file extension"""
    files = {'file': ('bad.txt', b'data', 'text/plain')}
    resp = await client.put('/api/forms/507f1f77bcf86cd799439011/update', files=files)
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_update_form_valid(client: httpx.AsyncClient, monkeypatch):
    """Test PUT /api/forms/<id>/update with a valid file"""
    test_file_path = os.path.join(os.path.dirname(__file__), '..', 'test_xlsforms_valid', 'valid_form_1.xlsx')
    if not os.path.exists(test_file_path):
        pytest.skip("Test Excel file not found")
        
    # Mock update_form to succeed and get_form_by_id / get_questions / get_options to return something
    async def mock_update_form(*args):
        return True
    async def mock_get_form(form_id):
        return {"id": form_id, "formId": "valid_form_1", "version": "1.0"}
    async def mock_get_questions(form_id):
        return []
    async def mock_get_options(form_id):
        return []
        
    monkeypatch.setattr(main.db_service, 'update_form', mock_update_form)
    monkeypatch.setattr(main.db_service, 'get_form_by_id', mock_get_form)
    monkeypatch.setattr(main.db_service, 'get_questions_by_form_id', mock_get_questions)
    monkeypatch.setattr(main.db_service, 'get_options_by_form_id', mock_get_options)
    
    with open(test_file_path, 'rb') as f:
        files = {'file': ('valid_form_1.xlsx', f, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')}
        resp = await client.put('/api/forms/507f1f77bcf86cd799439011/update', files=files)
        
    assert resp.status_code == 200
    body = resp.json()
    assert 'form' in body
    assert body['form']['formId'] == 'valid_form_1'


@pytest.mark.asyncio
async def test_get_form_preview_cached_and_evicted(client: httpx.AsyncClient, monkeypatch):
    """Test GET /api/forms/<id>/preview returns slice, caches, and evicts on delete"""
    form_id = '507f1f77bcf86cd799439011'
    main._preview_cache_evict()
    calls = 0

    async def mock_preview(fid, offset=0, limit=100):
        nonlocal calls
        calls += 1
        return {
            "form": {"id": fid, "title": "Huge Form", "language": "en", "version": "1.0.0", "created_at": ""},
            "questions": [{"id": "q1", "form_id": fid, "order": offset + 1, "title": "Q1", "view_sequence": 1, "input_type": 1}],
            "options": [{"id": "o1", "form_id": fid, "order": offset + 1, "option_id": 1, "label": "Yes"}],
            "questions_count": 40000,
            "options_count": 10000,
            "offset": offset,
            "limit": limit,
        }

    monkeypatch.setattr(main.db_service, 'get_form_preview', mock_preview, raising=False)
    r1 = await client.get(f'/api/forms/{form_id}/preview?offset=0&limit=100')
    assert r1.status_code == 200
    assert r1.json()['questions_count'] == 40000
    assert calls == 1

    # Second call hits server LRU cache
    r2 = await client.get(f'/api/forms/{form_id}/preview?offset=0&limit=100')
    assert r2.status_code == 200
    assert calls == 1

    # Delete evicts cached preview
    await client.delete(f'/api/forms/{form_id}')
    r3 = await client.get(f'/api/forms/{form_id}/preview?offset=0&limit=100')
    assert r3.status_code == 200
    assert calls == 2

