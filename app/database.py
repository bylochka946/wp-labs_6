from __future__ import annotations

import logging
from typing import Generator, Optional

from pymongo import MongoClient
from pymongo.database import Database

from .config import settings

logger = logging.getLogger(__name__)

_client: Optional[MongoClient] = None


def get_mongo_client() -> MongoClient:
    """
    Singleton MongoClient.

    В PyMongo клиент потокобезопасный и рассчитан на переиспользование.
    """
    global _client
    if _client is not None:
        return _client

    uri = settings.mongo_uri
    _client = MongoClient(uri, serverSelectionTimeoutMS=3000)
    # fail-fast: проверяем, что Mongo доступна
    _client.admin.command("ping")
    return _client


def get_db() -> Generator[Database, None, None]:
    """
    FastAPI dependency: отдаём объект Database.
    """
    client = get_mongo_client()
    db = client.get_default_database()
    if db is None:
        # Если в URI не указан dbname, используем DB_NAME из настроек
        db = client[settings.DB_NAME]
    yield db


def init_mongo(db: Database) -> None:
    """
    Инициализация коллекций и индексов.
    MongoDB не требует миграций как SQL, но индексы лучше создать заранее.
    """
    try:
        users = db["users"]
        items = db["items"]
        tokens = db["tokens"]

        # Users
        users.create_index("email", unique=True)
        users.create_index("yandex_id", unique=True, sparse=True)
        users.create_index("vk_id", unique=True, sparse=True)
        users.create_index("deleted_at")

        # Items
        items.create_index("owner_id")
        items.create_index("deleted_at")
        items.create_index([("created_at", -1)])

        # Tokens
        tokens.create_index("user_id")
        tokens.create_index("token_hash", unique=True)
        tokens.create_index("revoked")
        tokens.create_index("expires_at")
    except Exception as e:
        logger.warning(f"Mongo init failed (indexes not ensured). Reason: {e}")