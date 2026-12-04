"""Initialize backend-owned session configuration before serving requests."""
import os
import secrets
from pymongo import ReturnDocument
from db import db


async def initialize_session_configuration():
    if os.environ.get("JWT_SECRET"):
        return
    document = await db["runtime_secrets"].find_one_and_update(
        {"_id": "session_signing"},
        {"$setOnInsert": {"value": secrets.token_urlsafe(64)}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    os.environ["JWT_SECRET"] = document["value"]
