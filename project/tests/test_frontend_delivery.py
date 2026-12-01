import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.middleware.gzip import GZipMiddleware
from starlette.routing import Mount

from app.main import SinglePageAppFiles


class FrontendDeliveryTest(unittest.TestCase):
    def test_compression_and_cache_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = Path(directory)
            (dist / "assets").mkdir()
            (dist / "index.html").write_text("<h1>Atmos</h1>")
            asset = "assets/index-Ab12_cd3.js"
            script = "// Atmos frontend\n" * 200
            (dist / asset).write_text(script)

            files = GZipMiddleware(SinglePageAppFiles(directory=dist, html=True))
            with TestClient(Starlette(routes=[Mount("/", app=files)])) as client:
                response = client.get(f"/{asset}", headers={"Accept-Encoding": "gzip"})
                self.assertEqual(response.text, script)
                self.assertEqual(response.headers["Content-Encoding"], "gzip")
                self.assertIn("Accept-Encoding", response.headers["Vary"])
                self.assertEqual(response.headers["Cache-Control"], "public, max-age=31536000, immutable")

                unchanged = client.get(f"/{asset}", headers={"If-None-Match": response.headers["ETag"]})
                self.assertEqual(unchanged.status_code, 304)
                self.assertEqual(unchanged.headers["Cache-Control"], response.headers["Cache-Control"])
                self.assertEqual(client.get("/welcome").headers["Cache-Control"], "no-cache")
                self.assertEqual(client.get("/assets/missing-Ab12_cd3.js").status_code, 404)
