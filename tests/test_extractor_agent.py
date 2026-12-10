"""Tests for Step 1 Wave-Guided Extractor Agent using DependencyGraph + Docs."""

import tempfile
import unittest
from pathlib import Path

from f2jax.extractor import run_step1_pipeline
from f2jax.storage import LocalJobStorage


BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


class TestExtractorAgent(unittest.TestCase):
    def test_wave_guided_context_and_knowledge_cards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st = LocalJobStorage(Path(tmp) / "storage")
            job = st.create_from_local_path(BENCHMARKS / "heat2d_f77")
            st.attach_doc(job.job_id, "physics_note.md", "2D Heat Diffusion with Dirichlet zero boundary.")

            done = run_step1_pipeline(st, job.job_id)
            self.assertEqual(done.status, "knowledge_ready")
            self.assertIsNotNone(done.dependency_graph)
            self.assertIsNotNone(done.knowledge)

            cards = done.knowledge.unit_cards
            self.assertIn("heat2d::HEAT2D_STEP", cards)
            self.assertIn("heat2d::HEAT2D_SOLVE", cards)

            solve_card = cards["heat2d::HEAT2D_SOLVE"]
            self.assertEqual(solve_card.wave_index, 1)
            self.assertIn("heat2d::HEAT2D_STEP", solve_card.context_used["callees_read"])
            self.assertIn("physics_note.md", solve_card.context_used["docs_consulted"])
            self.assertIn("HEAT2D_STEP", solve_card.math_and_physics)

    def test_extractor_skips_timer_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "mini_repo"
            src.mkdir()
            (src / "ftimings.f90").write_text("SUBROUTINE timer_junk()\nEND SUBROUTINE\n", encoding="utf-8")
            (src / "solver.f90").write_text(
                "SUBROUTINE core_kernel(n, x)\nINTEGER, INTENT(IN) :: n\nREAL(8), INTENT(INOUT) :: x(n)\n! mode 0 check\nEND SUBROUTINE\n",
                encoding="utf-8",
            )
            st = LocalJobStorage(Path(tmp) / "storage")
            job = st.create_from_local_path(src)
            done = run_step1_pipeline(st, job.job_id)
            assert done.knowledge is not None
            self.assertNotIn("ftimings::TIMER_JUNK", done.knowledge.unit_cards)
            self.assertIn("solver::CORE_KERNEL", done.knowledge.unit_cards)
            self.assertIn("ftimings.f90", done.knowledge.triage_decisions["skip_timer_or_plumbing"])


if __name__ == "__main__":
    unittest.main()
