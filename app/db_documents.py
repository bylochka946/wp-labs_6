from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UserDoc(BaseModel):
    """
    Внутренняя модель пользователя (то, с чем работает сервисный слой).

    В Mongo документ хранится с ключом `_id`, но наружу (API) мы отдаём `id`.
    """

    id: UUID
    email: str
    password_hash: Optional[str] = None
    yandex_id: Optional[str] = None
    vk_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ItemDoc(BaseModel):
    id: UUID
    name: str
    description: Optional[str] = None
    status: str = "active"
    owner_id: UUID
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class TokenDoc(BaseModel):
    id: UUID
    user_id: UUID
    token_hash: str
    expires_at: datetime
    revoked: bool = False
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


def _pop_mongo_id(doc: dict[str, Any]) -> dict[str, Any]:
    """
    Mongo -> app: переносим `_id` в `id`.
    """
    if "_id" in doc and "id" not in doc:
        doc["id"] = doc.pop("_id")
    return doc


def mongo_user(doc: Optional[dict[str, Any]]) -> Optional[UserDoc]:
    if not doc:
        return None
    return UserDoc.model_validate(_pop_mongo_id(doc))


def mongo_item(doc: Optional[dict[str, Any]]) -> Optional[ItemDoc]:
    if not doc:
        return None
    return ItemDoc.model_validate(_pop_mongo_id(doc))


def mongo_token(doc: Optional[dict[str, Any]]) -> Optional[TokenDoc]:
    if not doc:
        return None
    return TokenDoc.model_validate(_pop_mongo_id(doc))

