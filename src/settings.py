from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Construite par docker-entrypoint.sh à partir de DB_USER / DB_HOST / DB_NAME et du secret db_password
    database_url: str
    jwt_secret: str
    log_level: str = "INFO"
    # Suppression des comptes (pull auprès d'auth-service). Désactivée si l'une des deux manque.
    auth_service_url: str | None = None
    deletion_token: str | None = None

    model_config = {"env_file": ".env", "extra": "allow"}


settings = Settings()
