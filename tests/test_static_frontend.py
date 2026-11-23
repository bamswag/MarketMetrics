import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.main as main_module


class FrontendFileResolutionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        temp_root = Path(self.temp_dir.name)
        self.static_root = temp_root / "dist"
        self.static_root.mkdir()
        self.valid_file = self.static_root / "nested" / "app.js"
        self.valid_file.parent.mkdir()
        self.valid_file.write_text("console.log('safe');", encoding="utf-8")
        self.outside_file = temp_root / "outside.txt"
        self.outside_file.write_text("outside-static-root", encoding="utf-8")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_valid_file_resolves_inside_static_root(self):
        resolved_file = main_module._resolve_frontend_file(self.static_root, "nested/app.js")

        self.assertEqual(resolved_file, self.valid_file.resolve())

    def test_safe_missing_file_returns_none_for_spa_fallback(self):
        resolved_file = main_module._resolve_frontend_file(self.static_root, "instrument/AAPL")

        self.assertIsNone(resolved_file)

    def test_parent_traversal_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            main_module._resolve_frontend_file(self.static_root, "../outside.txt")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(raised.exception.detail, "Not found")

    def test_external_symlink_is_rejected(self):
        (self.static_root / "escape.txt").symlink_to(self.outside_file)

        with self.assertRaises(HTTPException) as raised:
            main_module._resolve_frontend_file(self.static_root, "escape.txt")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(raised.exception.detail, "Not found")


@unittest.skipUnless(main_module.static_dir.is_dir(), "frontend production build is required")
class FrontendStaticRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main_module.app)
        cls.frontend_endpoint = staticmethod(
            next(
                route.endpoint
                for route in main_module.app.routes
                if getattr(route, "name", None) == "frontend_app"
            )
        )

    @classmethod
    def tearDownClass(cls):
        cls.client.close()

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        temp_root = Path(self.temp_dir.name)
        self.static_root = temp_root / "dist"
        self.static_root.mkdir()
        (self.static_root / "index.html").write_text("<main>MarketMetrics</main>", encoding="utf-8")
        (self.static_root / "favicon.svg").write_text("<svg>favicon</svg>", encoding="utf-8")
        (self.static_root / "icons.svg").write_text("<svg>icons</svg>", encoding="utf-8")
        nested_dir = self.static_root / "nested"
        nested_dir.mkdir()
        (nested_dir / "app.js").write_text("console.log('safe');", encoding="utf-8")

        self.outside_content = b"outside-static-root"
        self.outside_file = temp_root / "outside.txt"
        self.outside_file.write_bytes(self.outside_content)
        (self.static_root / "escape.txt").symlink_to(self.outside_file)

        self.static_dir_patch = patch.object(main_module, "static_dir", self.static_root)
        self.static_dir_patch.start()

    def tearDown(self):
        self.static_dir_patch.stop()
        self.temp_dir.cleanup()

    def test_raw_parent_traversal_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            self.frontend_endpoint(full_path="../outside.txt")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(raised.exception.detail, "Not found")

    def test_encoded_parent_traversal_is_rejected_without_file_content(self):
        for traversal_path in ("/%2e%2e/outside.txt", "/%2E%2E/outside.txt"):
            with self.subTest(traversal_path=traversal_path):
                response = self.client.get(traversal_path)

                self.assertEqual(response.status_code, 404)
                self.assertNotIn(self.outside_content, response.content)

    def test_symlink_resolving_outside_static_root_is_rejected(self):
        response = self.client.get("/escape.txt")

        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.outside_content, response.content)

    def test_valid_static_file_is_served(self):
        response = self.client.get("/nested/app.js")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "console.log('safe');")

    def test_safe_unknown_frontend_route_returns_spa_entrypoint(self):
        response = self.client.get("/instrument/AAPL")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "<main>MarketMetrics</main>")

    def test_named_frontend_files_remain_available(self):
        favicon_response = self.client.get("/favicon.svg")
        icons_response = self.client.get("/icons.svg")

        self.assertEqual(favicon_response.status_code, 200)
        self.assertEqual(favicon_response.text, "<svg>favicon</svg>")
        self.assertEqual(icons_response.status_code, 200)
        self.assertEqual(icons_response.text, "<svg>icons</svg>")

    def test_registered_api_route_is_not_handled_by_spa_fallback(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertIn(response.json()["status"], {"ok", "degraded"})
        self.assertIn("database", response.json())


if __name__ == "__main__":
    unittest.main()
