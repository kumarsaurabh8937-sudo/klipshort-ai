"""Startup checks that do not require Firebase, R2, Redis, or media models."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

import config
from main import app


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_public_api_and_protected_routes(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("KlipShort AI", response.json()["message"])
        self.assertEqual(self.client.get("/api/v1/users/me/credits").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/jobs/test").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/stats").status_code, 403)

    def test_invalid_token_rejected(self):
        with patch("routers.jobs.verify_firebase_token", new=AsyncMock(return_value=None)):
            response = self.client.get(
                "/api/v1/users/me/credits", headers={"Authorization": "Bearer invalid"}
            )
        self.assertEqual(response.status_code, 401)

    def test_allowed_cors_preflight(self):
        response = self.client.options(
            "/api/v1/upload",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "http://localhost:3000")

    def test_health_reports_dependency_failures(self):
        with patch("redis.from_url", side_effect=ConnectionError), patch(
            "utils.firebase_auth._init_firebase", side_effect=ValueError("missing configuration")
        ):
            data = self.client.get("/health").json()
        self.assertEqual(data["status"], "degraded")
        self.assertFalse(data["redis_connected"])
        self.assertFalse(data["firebase_connected"])

    def test_health_requires_database_connectivity(self):
        with patch("redis.from_url", return_value=MagicMock()), patch(
            "utils.firebase_auth._init_firebase"
        ), patch("firebase_admin.firestore.client", side_effect=ConnectionError):
            data = self.client.get("/health").json()
        self.assertEqual(data["status"], "degraded")
        self.assertTrue(data["redis_connected"])
        self.assertFalse(data["firebase_connected"])

    def test_health_when_dependencies_respond(self):
        with patch("redis.from_url", return_value=MagicMock()), patch(
            "utils.firebase_auth._init_firebase"
        ), patch("firebase_admin.firestore.client", return_value=MagicMock()):
            data = self.client.get("/health").json()
        self.assertEqual(data["status"], "healthy")
        self.assertTrue(data["redis_connected"])
        self.assertTrue(data["firebase_connected"])

    def test_environment_file_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            backend = project / "backend"
            backend.mkdir()
            (project / ".env").write_text("SETUP_TEST_ROOT=loaded\nSETUP_TEST_SHARED=root\n")
            (backend / ".env").write_text("SETUP_TEST_SHARED=backend\nSETUP_TEST_PROCESS=file\n")
            with patch.object(config, "__file__", str(backend / "config.py")), patch.dict(
                os.environ, {"SETUP_TEST_PROCESS": "process"}, clear=True
            ):
                config.load_environment()
                self.assertEqual(os.environ["SETUP_TEST_ROOT"], "loaded")
                self.assertEqual(os.environ["SETUP_TEST_SHARED"], "backend")
                self.assertEqual(os.environ["SETUP_TEST_PROCESS"], "process")


if __name__ == "__main__":
    unittest.main()
