"""Application settings. Values come from environment variables (or backend/.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


class Settings:
    def __init__(self) -> None:
        self.app_name = "HeatShed API"
        self.version = "1.0.0-final"
        self.db_path = Path(os.getenv("HEATSHED_DB", str(BACKEND_DIR / "heatshed.db")))
        origins = os.getenv("HEATSHED_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
        self.cors_origins = [o.strip() for o in origins.split(",") if o.strip()]


def get_settings() -> Settings:
    # Read fresh each call so tests can point HEATSHED_DB at a temporary file.
    return Settings()
