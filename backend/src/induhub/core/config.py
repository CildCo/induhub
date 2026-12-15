from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INDUHUB_", env_file=".env", extra="ignore"
    )

    app_name: str = "InduHub"
    version: str = "0.1.0"
    api_prefix: str = "/api/v1"
    metrics_enabled: bool = True
    database_url: str = "sqlite:///./induhub.db"
    jwt_secret: str = "change-me-in-production-before-deploying"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    # Browser-facing origin used in SSO redirects. It must proxy `/api` to this
    # backend so the OIDC redirect URI `<public_url>/api/v1/auth/sso/callback`
    # reaches the API (the Vite dev server does this by default).
    public_url: str = "http://localhost:5173"
    cors_origins: list[str] = ["http://localhost:5173"]
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_platform_username: str = "induhub-platform"
    mqtt_platform_password: str = "change-me-platform"
    collector_token: str = "change-me-collector"
    # Production deployments must provide a persistent external key. The
    # development fallback keeps local runs working without extra setup.
    config_key: str = "change-me-config-key"
    collector_require_instance_token: bool = False
    driver_write_rate_limit: int = 60
    driver_write_ttl_seconds: int = 30
    driver_write_tolerance: float = 0.001
    driver_log_retention_rows: int = 500
    driver_log_retention_days: int = 7
    driver_host_per_instance: bool = False
    driver_host_image: str = "induhub/driver-host:0.1.0"
    driver_host_api_url: str = "http://induhub-api:8000"
    driver_host_namespace: str = "induhub"
    driver_host_mqtt_broker: str = "induhub-mosquitto"
    driver_host_mqtt_port: int = 1883
    driver_host_storage_size: str = "2Gi"
    driver_host_editor_enabled: bool = True
    driver_host_editor_user: str = "induhub"
    driver_host_buffer_bytes: int = 67108864
    driver_host_buffer_files: int = 20000
    telemetry_stale_seconds: int = 300
    node_package_max_bytes: int = 20971520
    node_package_signing_key_file: str | None = None
    command_timeout_seconds: int = 30
    command_max_retries: int = 1
    ca_cert_file: str | None = None
    ca_key_file: str | None = None
    ca_key_password: str | None = None
    cert_default_days: int = 365
    ota_storage_dir: str = "./ota-storage"
    ota_max_bytes: int = 536870912
    ota_signing_key_file: str | None = None
    ota_enabled: bool = True
    channel_secret: str | None = None
    channel_allow_private: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_starttls: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
