"""Integration tests for Step 1 FastAPI App & Web UI endpoints."""

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from f2jax.web import create_app


REPO_ROOT = Path(__file__).resolve().parents[1]


class TestStep1App(unittest.TestCase):
    def test_step1_app_ingest_extract_attach_docs_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(storage_root=Path(tmp) / "storage", workspace_root=REPO_ROOT)
            client = TestClient(app)

            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/static/app.js").status_code, 200)
            self.assertEqual(client.get("/api/health").json()["scope"], "step1_storage_graph_extractor")

            # Ingest benchmarks via local_path
            r_ing = client.post("/api/jobs/ingest", json={"kind": "local_path", "location": "benchmarks"})
            self.assertEqual(r_ing.status_code, 200)
            data = r_ing.json()
            job_id = data["job_id"]
            self.assertEqual(data["status"], "knowledge_ready")
            self.assertEqual(data["dependency_graph"]["metrics"]["unit_count"], 9)
            self.assertIn("POISSON_CG_MOD::SOLVE_CG_1D", data["knowledge"]["unit_cards"])

            # Attach doc & re-extract
            r_doc = client.post(
                f"/api/jobs/{job_id}/docs",
                json={"filename": "blog_notes.md", "content": "Explains CG preconditioning."},
            )
            self.assertEqual(r_doc.status_code, 200)
            self.assertIn("blog_notes.md", r_doc.json()["attached_docs"])

            # Inspect stored file inside dump
            r_files = client.get(f"/api/jobs/{job_id}/files")
            self.assertEqual(r_files.status_code, 200)
            self.assertTrue(len(r_files.json()["files"]) >= 5)

            # Ingest 3-line snippet
            r_snip = client.post(
                "/api/jobs/ingest",
                json={
                    "kind": "snippet",
                    "filename": "tiny.f90",
                    "code": "SUBROUTINE add1(x)\nREAL(8) :: x\nx = x + 1.0d0\nEND SUBROUTINE\n",
                },
            )
            self.assertEqual(r_snip.status_code, 200)
            self.assertIn("tiny::ADD1", r_snip.json()["knowledge"]["unit_cards"])

            # Delete job dump
            self.assertEqual(client.delete(f"/api/jobs/{job_id}").status_code, 200)
            self.assertEqual(client.get(f"/api/jobs/{job_id}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
