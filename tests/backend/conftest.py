import os
import sys
import httpx
import pytest_asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "backend"))
import main
import services.xlsform_parser


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture(autouse=True)
async def mock_db_services(monkeypatch):
    async def noop():
        pass

    monkeypatch.setattr(main, "connect_to_mongo", noop)
    monkeypatch.setattr(main, "close_mongo_connection", noop)

    class MockDatabaseService:
        async def get_all_forms(self): return []
        async def get_form_by_id(self, form_id: str): return None
        async def get_questions_by_form_id(self, form_id: str): return []
        async def get_options_by_form_id(self, form_id: str): return []
        async def save_form(self, form_data): return "507f1f77bcf86cd799439011"
        async def save_questions(self, questions, form_id): return []
        async def save_options(self, options, form_id): return []
        async def delete_form(self, form_id): return True
        async def delete_all_forms(self): return {"forms": 1, "questions": 1, "options": 1}
        async def update_form(self, form_id, form_data, questions, options): return True

    monkeypatch.setattr(main, "db_service", MockDatabaseService())
    monkeypatch.setattr(services.xlsform_parser, "DatabaseService", MockDatabaseService)
