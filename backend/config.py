"""Load local environment files before importing application settings."""
from pathlib import Path
import os
from dotenv import load_dotenv


def load_environment() -> None:
    backend_dir = Path(__file__).resolve().parent
    # Process environment wins; backend/.env takes precedence over root .env.
    load_dotenv(backend_dir / ".env", override=False)
    load_dotenv(backend_dir.parent / ".env", override=False)
    # The project-local Windows tools work without modifying the system PATH.
    tools_dir = backend_dir.parent / "tools" / "ffmpeg" / "bin"
    if tools_dir.is_dir() and str(tools_dir) not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = str(tools_dir) + os.pathsep + os.environ.get("PATH", "")
