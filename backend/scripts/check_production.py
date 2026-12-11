"""Readiness report that prints names/status only, never credential values."""
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlparse
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import load_environment
load_environment()
from services.payment_service import settings


def checks():
    required = ("FIREBASE_ADMIN_PROJECT_ID", "FIREBASE_ADMIN_CLIENT_EMAIL", "FIREBASE_ADMIN_PRIVATE_KEY",
                "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME", "REDIS_URL")
    result = {key + " configured": bool(os.getenv(key)) for key in required}
    origins = [x.strip().rstrip("/") for x in os.getenv("ALLOWED_ORIGINS", "").split(",") if x.strip()]
    result["Explicit public HTTPS frontend origin"] = bool(origins) and all(
        urlparse(x).scheme == "https" and urlparse(x).hostname not in (None, "localhost", "127.0.0.1") and "*" not in x
        for x in origins)
    config = settings()
    result["Payment provider, prices and merchant support configured"] = config["enabled"]
    result["Live payments explicitly enabled"] = config["enabled"] and config["mode"] == "live"
    return result


if __name__ == "__main__":
    report = checks()
    print(json.dumps({"ready_for_paid_launch": all(report.values()), "checks": report}, indent=2))
    sys.exit(0 if all(report.values()) else 1)
