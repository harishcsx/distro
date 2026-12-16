from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RADIOFED_", env_file=".env", extra="ignore")

    node_id: str = "hospital-a"
    node_kind: str = "hospital"  # hospital | research
    display_name: str = "Hospital A"
    data_dir: Path = Path("data/nodes/hospital-a")  # this node's own volume (read-only data)
    state_dir: Path = Path("runs/hospital-a")  # db, uploads, local model state
    database_url: str = ""
    jwt_secret: str = "dev-only-change-me-node-secret-a"
    aggregator_url: str = "http://127.0.0.1:8000"
    node_api_key: str = ""
    image_size: int = 224
    eval_max: int = 300
    torch_threads: int = 1
    heartbeat_s: float = 5.0
    worklist_size: int = 40
    demo_password: str = "demo-pass"
    certs_dir: Path = Path("infra/certs")
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    disable_background: bool = False  # tests

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.state_dir / 'node.db'}"

    @property
    def is_research(self) -> bool:
        return self.node_kind == "research"


settings = Settings()
