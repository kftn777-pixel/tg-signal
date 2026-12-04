"""Private screenshot storage in the application's MongoDB database."""
import os
from gridfs import GridFS
from pymongo import MongoClient

APP = "signal-trader"
_client = None


def _files():
    global _client
    if _client is None:
        _client = MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=10000)
    return GridFS(_client[os.environ["DB_NAME"]])


def put_object(path: str, data: bytes, content_type: str) -> dict:
    files = _files()
    old = list(files.find({"filename": path}, {"_id": 1}))
    file_id = files.put(data, filename=path, contentType=content_type)
    for item in old:
        files.delete(item._id)
    return {"path": path, "id": str(file_id)}


def get_object(path: str) -> tuple:
    item = _files().find_one({"filename": path}, sort=[("uploadDate", -1)])
    if item is None:
        raise FileNotFoundError(path)
    return item.read(), item.content_type or "application/octet-stream"
