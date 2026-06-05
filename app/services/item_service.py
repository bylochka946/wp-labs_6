from datetime import datetime
from typing import List, Tuple, Optional
from uuid import UUID
from uuid import uuid4

from pymongo.database import Database
from pymongo import ReturnDocument

from app.common.cache.cache_keys import CacheKeys
from app.common.cache.redis_cache import cache
from app.db_documents import ItemDoc, mongo_item
from app.schemas.item import ItemCreate, ItemUpdate, PaginationParams, ItemResponse

class ItemService:

    @staticmethod
    def _invalidate_items_cache(item_id: Optional[UUID] = None) -> None:
        """
        Инвалидация кеша items
        """
        # Списки (все страницы/лимиты)
        cache.delete_by_pattern(CacheKeys.items_list_pattern())

        # Конкретный элемент (если ключ используется)
        if item_id is not None:
            cache.delete(CacheKeys.item_by_id(item_id))
    
    @staticmethod
    def create_item(db: Database, item_data: ItemCreate, owner_id: UUID) -> ItemDoc:
        """Создание нового элемента с привязкой к владельцу"""
        items = db["items"]
        now = datetime.utcnow()
        doc = {
            "_id": str(uuid4()),
            **item_data.model_dump(),
            "owner_id": str(owner_id),
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
        items.insert_one(doc)
        db_item = mongo_item(doc)
        assert db_item is not None

        # Важно: после записи инвалидируем кеш
        ItemService._invalidate_items_cache()
        return db_item
    
    @staticmethod
    def get_item_by_id(db: Database, item_id: UUID) -> Optional[ItemDoc]:
        """Получение элемента по ID (исключая удалённые)"""
        items = db["items"]
        doc = items.find_one({"_id": str(item_id), "deleted_at": None})
        return mongo_item(doc)

    @staticmethod
    def get_item_by_id_cached(db: Database, item_id: UUID) -> Optional[dict]:
        """
        Получение элемента с кешированием (cache-aside).
        Возвращает dict, чтобы FastAPI мог сериализовать без ORM.
        """
        key = CacheKeys.item_by_id(item_id)
        cached = cache.get_json(key)
        if cached is not None:
            return cached

        item = ItemService.get_item_by_id(db, item_id)
        if item is None:
            return None

        payload = ItemResponse.model_validate(item).model_dump(mode="json")
        cache.set_json(key, payload, ttl_seconds=cache.get_default_ttl())
        return payload
    
    @staticmethod
    def get_items_paginated(
        db: Database, 
        pagination: PaginationParams
    ) -> Tuple[List[ItemDoc], int]:
        """
        Получение списка с пагинацией.
        """
        offset = (pagination.page - 1) * pagination.limit

        items_col = db["items"]
        filt = {"deleted_at": None}
        total = items_col.count_documents(filt)

        cursor = (
            items_col.find(filt)
            .sort("created_at", -1)
            .skip(offset)
            .limit(pagination.limit)
        )
        items = [mongo_item(d) for d in cursor]
        # mongo_item может вернуть None только если d пустой (не бывает тут), но для mypy:
        return [i for i in items if i is not None], int(total)

    @staticmethod
    def get_items_paginated_cached(db: Database, pagination: PaginationParams) -> dict:
        """
        Cache-Aside для списка /items.
        """
        key = CacheKeys.items_list(page=pagination.page, limit=pagination.limit)
        cached = cache.get_json(key)
        if cached is not None:
            return cached

        items, total = ItemService.get_items_paginated(db, pagination)
        items_payload = [ItemResponse.model_validate(i).model_dump(mode="json") for i in items]

        # Формат совместим с текущим API (data + meta)
        total_pages = (total + pagination.limit - 1) // pagination.limit if total > 0 else 0
        payload = {
            "data": items_payload,
            "meta": {
                "total": total,
                "page": pagination.page,
                "limit": pagination.limit,
                "totalPages": total_pages,
            },
        }

        cache.set_json(key, payload, ttl_seconds=cache.get_default_ttl())
        return payload
    
    @staticmethod
    def update_item(
        db: Database, 
        item_id: UUID,
        item_data: ItemUpdate,
        full_update: bool = False
    ) -> Optional[ItemDoc]:
        """Обновление элемента (полное или частичное)"""
        items = db["items"]

        update_data = item_data.model_dump() if full_update else item_data.model_dump(exclude_unset=True)
        update_data["updated_at"] = datetime.utcnow()

        doc = items.find_one_and_update(
            {"_id": str(item_id), "deleted_at": None},
            {"$set": update_data},
            return_document=ReturnDocument.AFTER,
        )
        updated = mongo_item(doc)
        if updated is None:
            return None

        ItemService._invalidate_items_cache(item_id=item_id)
        return updated
    
    @staticmethod
    def soft_delete_item(db: Database, item_id: UUID) -> bool:
        """Мягкое удаление: помечаем запись как удалённую"""
        items = db["items"]
        res = items.update_one(
            {"_id": str(item_id), "deleted_at": None},
            {"$set": {"deleted_at": datetime.utcnow(), "updated_at": datetime.utcnow()}},
        )
        if res.matched_count == 0:
            return False

        ItemService._invalidate_items_cache(item_id=item_id)
        return True
    
    @staticmethod
    def check_ownership(db: Database, item_id: UUID, owner_id: UUID) -> bool:
        """
        Проверка владения элементом.
        """
        db_item = ItemService.get_item_by_id(db, item_id)
        if not db_item:
            return False
        
        return db_item.owner_id == owner_id