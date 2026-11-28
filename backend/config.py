"""Load local environment files before importing application settings."""
from pathlib import Path
from dotenv import load_dotenv


def load_environment() -> None:
    backend_dir = Path(__file__).resolve().parent
    # Process environment wins; backend/.env takes precedence over root .env.
    load_dotenv(backend_dir / ".env", override=False)
    load_dotenv(backend_dir.parent / ".env", override=False)
