from datetime import datetime, timedelta
from typing import Optional, Tuple
from uuid import UUID
from uuid import uuid4

from pymongo.database import Database

from app.db_documents import UserDoc, TokenDoc, mongo_user, mongo_token
from app.schemas.auth import UserRegister, UserLogin
from app.utils.hashing import PasswordHasher, TokenHasher
from app.utils.jwt import JWTService
from app.config import settings
from app.common.cache.cache_keys import CacheKeys
from app.common.cache.redis_cache import cache


class AuthManager:
    """Менеджер аутентификации - бизнес-логика"""

    @staticmethod
    def _register_access_jti_in_redis(user_id: UUID, access_token: str) -> None:
        """
        Сохраняем JTI access токена в Redis с TTL = срок жизни access токена.

        Ключ: wp:auth:user:{userId}:access:jti:{jti}
        Значение: "valid" (можно и userId, но без персональных данных)
        """
        payload = JWTService.verify_access_token(access_token)
        if payload is None:
            return

        jti = payload.get("jti")
        if not jti:
            return

        ttl = settings.JWT_ACCESS_EXPIRATION * 60
        cache.set_string(CacheKeys.user_access_jti(user_id, str(jti)), "valid", ttl_seconds=ttl)
    
    @staticmethod
    def register_user(db: Database, register_data: UserRegister) -> UserDoc:
        """
        Регистрация нового пользователя.
        """
        users = db["users"]

        # Проверяем, нет ли уже пользователя с таким email (исключая удалённых)
        existing = users.find_one({"email": register_data.email, "deleted_at": None})
        
        if existing:
            raise ValueError("User with this email already exists")
        
        # Хешируем пароль (bcrypt автоматически генерирует соль)
        password_hash = PasswordHasher.hash_password(register_data.password)
        
        now = datetime.utcnow()
        doc = {
            "_id": str(uuid4()),
            "email": register_data.email,
            "password_hash": password_hash,
            "yandex_id": None,
            "vk_id": None,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }

        users.insert_one(doc)
        user = mongo_user(doc)
        assert user is not None
        return user
    
    @staticmethod
    def register_and_login(
        db: Database, 
        register_data: UserRegister
    ) -> Tuple[UserDoc, str, str]:
        """
        Регистрация с автоматическим входом.
        """
        # Регистрируем пользователя
        user = AuthManager.register_user(db, register_data)
        
        # Генерируем токены
        access_token = JWTService.create_access_token(user.id)
        refresh_token = JWTService.create_refresh_token(user.id)

        # Регистрируем access jti в Redis (для мгновенной инвалидации)
        AuthManager._register_access_jti_in_redis(user.id, access_token)
        
        # Сохраняем хеш refresh токена в MongoDB
        refresh_token_hash = TokenHasher.hash_token(refresh_token)
        expires_at = datetime.utcnow() + timedelta(minutes=settings.JWT_REFRESH_EXPIRATION)

        tokens = db["tokens"]
        tokens.insert_one(
            {
                "_id": str(uuid4()),
                "user_id": str(user.id),
                "token_hash": refresh_token_hash,
                "expires_at": expires_at,
                "revoked": False,
                "created_at": datetime.utcnow(),
            }
        )
        
        return user, access_token, refresh_token
    
    @staticmethod
    def login_user(
        db: Database,
        login_data: UserLogin
    ) -> Tuple[UserDoc, str, str]:
        """
        Вход пользователя (логин).
        """
        users = db["users"]
        doc = users.find_one({"email": login_data.email, "deleted_at": None})
        user = mongo_user(doc)
        
        if not user:
            raise ValueError("Invalid email or password")
        
        # Проверяем, есть ли у пользователя пароль (не OAuth пользователь)
        if not user.password_hash:
            raise ValueError("Invalid email or password")
        
        # Проверяем пароль
        if not PasswordHasher.verify_password(login_data.password, user.password_hash):
            raise ValueError("Invalid email or password")
        
        # Генерируем токены
        access_token = JWTService.create_access_token(user.id)
        refresh_token = JWTService.create_refresh_token(user.id)

        AuthManager._register_access_jti_in_redis(user.id, access_token)
        
        # Сохраняем хеш refresh токена в MongoDB (для возможности отзыва)
        refresh_token_hash = TokenHasher.hash_token(refresh_token)
        expires_at = datetime.utcnow() + timedelta(minutes=settings.JWT_REFRESH_EXPIRATION)

        tokens = db["tokens"]
        tokens.insert_one(
            {
                "_id": str(uuid4()),
                "user_id": str(user.id),
                "token_hash": refresh_token_hash,
                "expires_at": expires_at,
                "revoked": False,
                "created_at": datetime.utcnow(),
            }
        )
        
        return user, access_token, refresh_token
    
    @staticmethod
    def refresh_tokens(
        db: Database, 
        refresh_token: str
    ) -> Tuple[str, str]:
        """
        Обновление пары токенов.
        """
        # Проверяем валидность токена (подпись, срок)
        payload = JWTService.verify_refresh_token(refresh_token)
        if payload is None:
            raise ValueError("Invalid or expired refresh token")
        
        # Извлекаем ID пользователя
        user_id = payload.get("sub")
        if not user_id:
            raise ValueError("Invalid token payload")
        
        # Хешируем предоставленный токен для поиска в БД
        token_hash = TokenHasher.hash_token(refresh_token)
        
        tokens = db["tokens"]
        doc = tokens.find_one({"token_hash": token_hash, "user_id": str(UUID(user_id))})
        token_record = mongo_token(doc)
        
        if not token_record:
            raise ValueError("Token not found in database")
        
        # Проверяем, что токен не отозван
        if token_record.revoked:
            raise ValueError("Token has been revoked")
        
        # Проверяем срок действия
        if token_record.expires_at < datetime.utcnow():
            raise ValueError("Token has expired")
        
        # Генерируем новую пару токенов
        new_access_token = JWTService.create_access_token(UUID(user_id))
        new_refresh_token = JWTService.create_refresh_token(UUID(user_id))

        AuthManager._register_access_jti_in_redis(UUID(user_id), new_access_token)
        
        # Отзываем старый токен
        # Отзываем старый refresh токен
        tokens.update_one({"_id": str(token_record.id)}, {"$set": {"revoked": True}})

        # Сохраняем новый refresh токен
        new_token_hash = TokenHasher.hash_token(new_refresh_token)
        new_expires_at = datetime.utcnow() + timedelta(minutes=settings.JWT_REFRESH_EXPIRATION)

        tokens.insert_one(
            {
                "_id": str(uuid4()),
                "user_id": str(UUID(user_id)),
                "token_hash": new_token_hash,
                "expires_at": new_expires_at,
                "revoked": False,
                "created_at": datetime.utcnow(),
            }
        )
        
        return new_access_token, new_refresh_token
    
    @staticmethod
    def logout_user(db: Database, refresh_token: str) -> bool:
        """
        Завершение текущей сессии (отзыв токена).
        """
        token_hash = TokenHasher.hash_token(refresh_token)
        
        tokens = db["tokens"]
        res = tokens.update_one({"token_hash": token_hash, "revoked": False}, {"$set": {"revoked": True}})
        if res.matched_count > 0:
            return True
        
        return False
    
    @staticmethod
    def logout_all_user_sessions(db: Database, user_id: UUID) -> int:
        """
        Завершение всех сессий пользователя.
        """
        tokens = db["tokens"]
        res = tokens.update_many({"user_id": str(user_id), "revoked": False}, {"$set": {"revoked": True}})
        return int(res.modified_count)
    
    @staticmethod
    def get_user_by_id(db: Database, user_id: UUID) -> Optional[UserDoc]:
        """Получение пользователя по ID"""
        users = db["users"]
        doc = users.find_one({"_id": str(user_id), "deleted_at": None})
        return mongo_user(doc)
    
    @staticmethod
    def get_user_by_email(db: Database, email: str) -> Optional[UserDoc]:
        """Получение пользователя по email"""
        users = db["users"]
        doc = users.find_one({"email": email, "deleted_at": None})
        return mongo_user(doc)
