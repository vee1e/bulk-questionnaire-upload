import asyncio
import logging
import os
from urllib.parse import quote_plus

import certifi
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv()
logger = logging.getLogger(__name__)

DATABASE_NAME = os.getenv("DATABASE_NAME", "mform_bulk_upload")
MONGODB_URL = os.getenv("MONGODB_URL")
if not MONGODB_URL:
    user, pw, host = os.getenv("MONGODB_USER", ""), os.getenv("MONGODB_PASSWORD", ""), os.getenv("MONGODB_HOST", "localhost:27017")
    if user or pw:
        scheme = "mongodb+srv" if "." in host else "mongodb"
        suffix = "?retryWrites=true&w=majority" if scheme == "mongodb+srv" else ""
        MONGODB_URL = f"{scheme}://{user}:{quote_plus(pw)}@{host}/{DATABASE_NAME}{suffix}"
    else:
        MONGODB_URL = f"mongodb://{host}/{DATABASE_NAME}"

_kwargs = {"maxPoolSize": 50, "minPoolSize": 5}
if MONGODB_URL.lower().startswith("mongodb+srv://") or "tls=true" in MONGODB_URL.lower() or "ssl=true" in MONGODB_URL.lower():
    _kwargs["tlsCAFile"] = certifi.where()

async_client = AsyncIOMotorClient(MONGODB_URL, **_kwargs)
database = async_client[DATABASE_NAME]
forms_collection = database.forms
questions_collection = database.questions
options_collection = database.options


async def connect_to_mongo() -> None:
    await async_client.admin.command("ping")
    await asyncio.gather(
        questions_collection.create_index("form_id", background=True),
        questions_collection.create_index([("form_id", 1), ("order", 1)], background=True),
        options_collection.create_index("form_id", background=True),
        options_collection.create_index([("form_id", 1), ("order", 1), ("option_id", 1)], background=True),
        forms_collection.create_index([("created_at", -1)], background=True),
    )
    logger.info("Connected to MongoDB")


async def close_mongo_connection() -> None:
    async_client.close()
