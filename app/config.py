# app/config.py
import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    # Application Environment
    APP_ENV: str = os.getenv("APP_ENV", "development")
    
    # MongoDB Configuration
    # Основной способ настройки — через MONGO_URI.
    # DB_USER/DB_PASSWORD/DB_NAME оставляем, потому что:
    # - ими инициализируется Mongo в docker-compose (MONGO_INITDB_ROOT_*)
    # - из них удобно собирать URI по умолчанию для локального запуска
    DB_USER: str = os.getenv("DB_USER", "")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")
    DB_NAME: str = os.getenv("DB_NAME", "wp_labs")
    MONGO_URI: str = os.getenv("MONGO_URI", "")

    @property
    def mongo_uri(self) -> str:
        """
        Возвращает строку подключения к MongoDB.

        Приоритет:
        - если MONGO_URI задан — используем его
        - иначе собираем URI по умолчанию (локальный Mongo без auth)
        """
        if self.MONGO_URI:
            return self.MONGO_URI
        # fallback: локальный Mongo без авторизации (удобно для разработки)
        return f"mongodb://localhost:27017/{self.DB_NAME}"
    
    # JWT Configuration
    JWT_ACCESS_SECRET: str = os.getenv("JWT_ACCESS_SECRET", "access_secret_key")
    JWT_REFRESH_SECRET: str = os.getenv("JWT_REFRESH_SECRET", "refresh_secret_key")
    JWT_ACCESS_EXPIRATION: int = int(os.getenv("JWT_ACCESS_EXPIRATION", "15"))  # minutes
    JWT_REFRESH_EXPIRATION: int = int(os.getenv("JWT_REFRESH_EXPIRATION", "10080"))  # minutes (7 days)
    
    # OAuth Yandex Configuration
    YANDEX_CLIENT_ID: str = os.getenv("YANDEX_CLIENT_ID", "")
    YANDEX_CLIENT_SECRET: str = os.getenv("YANDEX_CLIENT_SECRET", "")
    YANDEX_REDIRECT_URI: str = os.getenv("YANDEX_REDIRECT_URI", "http://localhost:8000/auth/oauth/yandex/callback")
    
    # OAuth VK Configuration
    VK_CLIENT_ID: str = os.getenv("VK_CLIENT_ID", "")
    VK_CLIENT_SECRET: str = os.getenv("VK_CLIENT_SECRET", "")
    VK_REDIRECT_URI: str = os.getenv("VK_REDIRECT_URI", "http://localhost:8000/auth/oauth/vk/callback")
    
    # OAuth Provider URLs
    YANDEX_AUTH_URL: str = "https://oauth.yandex.ru/authorize"
    YANDEX_TOKEN_URL: str = "https://oauth.yandex.ru/token"
    YANDEX_USER_INFO_URL: str = "https://login.yandex.ru/info"
    
    VK_AUTH_URL: str = "https://oauth.vk.com/authorize"
    VK_TOKEN_URL: str = "https://oauth.vk.com/access_token"
    VK_USER_INFO_URL: str = "https://api.vk.com/method/users.get"

    # Redis / Cache Configuration
    REDIS_HOST: str = os.getenv("REDIS_HOST", "redis")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
    # Пароль хранится в env, в коде не хардкодим
    REDIS_PASSWORD: str = os.getenv("REDIS_PASSWORD", "")
    CACHE_TTL_DEFAULT: int = int(os.getenv("CACHE_TTL_DEFAULT", "300"))

settings = Settings()