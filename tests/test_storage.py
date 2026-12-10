"""Tests for Step 1 SourceStorage dump layer (Git URL clone, snippet, local path, docs)."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from f2jax.storage import LocalJobStorage


BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


class TestSourceStorage(unittest.TestCase):
    def test_snippet_local_doc_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = LocalJobStorage(Path(tmp) / "storage")

            j_snip = st.create_from_snippet("hello.f90", "SUBROUTINE foo(x)\nREAL(8) :: x\nx = 1.0d0\nEND SUBROUTINE\n")
            self.assertEqual(j_snip.status, "stored")
            self.assertEqual(st.read_source_file(j_snip.job_id, "hello.f90").splitlines()[0], "SUBROUTINE foo(x)")

            j_loc = st.create_from_local_path(BENCHMARKS / "heat2d_f77")
            files = {f["rel_path"] for f in st.list_stored_files(j_loc.job_id)}
            self.assertIn("heat2d.f", files)
            self.assertIn("grid_params.inc", files)

            j_doc = st.attach_doc(j_loc.job_id, "paper.md", "2D heat equation solver note.")
            self.assertIn("paper.md", j_doc.attached_docs)
            self.assertTrue((st.docs_dir(j_loc.job_id) / "paper.md").exists())

            self.assertEqual(len(st.list_jobs()), 2)
            self.assertTrue(st.delete_job(j_loc.job_id))
            self.assertIsNone(st.get_job(j_loc.job_id))

    def test_git_url_shallow_clone_and_url_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            origin_repo = tmp_path / "origin_repo"
            origin_repo.mkdir()
            (origin_repo / "kernel.f90").write_text("SUBROUTINE k()\nEND SUBROUTINE k\n", encoding="utf-8")
            subprocess.run(["git", "init"], cwd=origin_repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=origin_repo, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=origin_repo, check=True)
            subprocess.run(["git", "add", "."], cwd=origin_repo, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=origin_repo, check=True, capture_output=True)

            st = LocalJobStorage(tmp_path / "storage")
            file_url = origin_repo.resolve().as_uri()
            job = st.create_from_git_url(file_url)
            self.assertEqual(job.status, "stored")
            files = {f["rel_path"] for f in st.list_stored_files(job.job_id)}
            self.assertIn("kernel.f90", files)
            self.assertFalse((st.source_dir(job.job_id) / ".git").exists())

            with self.assertRaises(ValueError):
                st.create_from_git_url("https://gitlab.com/a/b; rm -rf /")


if __name__ == "__main__":
    unittest.main()
