from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RADIOFED_", env_file=".env", extra="ignore")

    node_id: str = "aggregator"
    data_dir: Path = Path("runs/aggregator")
    database_url: str = ""
    jwt_secret: str = "dev-only-change-me-aggregator-secret"
    fl_address: str = "0.0.0.0:8080"
    fl_public_address: str = "127.0.0.1:8080"  # address nodes dial
    # comma list "node_id=api_key" used to seed node registrations in simulation
    node_keys: str = ""
    admin_password: str = "admin-demo-pass"
    certs_dir: Path = Path("infra/certs")
    use_tls: bool = False
    artifacts_dir: Path = Path("artifacts")
    heartbeat_timeout_s: int = 30
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    mlflow_uri: str = ""

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir / 'aggregator.db'}"


settings = Settings()
