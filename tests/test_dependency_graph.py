"""Tests for Step 1 $0 DependencyGraph, Triage, #ifdef & External Library Detection."""

import tempfile
import unittest
from pathlib import Path

from f2jax.analyzer import build_dependency_graph


BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


class TestDependencyGraph(unittest.TestCase):
    def test_benchmarks_dependency_graph_waves(self) -> None:
        g = build_dependency_graph(BENCHMARKS)
        self.assertEqual(g.metrics["fortran_files"], 5)
        self.assertEqual(g.metrics["unit_count"], 9)
        self.assertGreaterEqual(len(g.migration_waves), 2)

        w0 = set(g.migration_waves[0])
        w1 = set(g.migration_waves[1])
        self.assertIn("heat2d::HEAT2D_STEP", w0)
        self.assertIn("heat2d::HEAT2D_SOLVE", w1)
        self.assertIn("heat2d::HEAT2D_STEP", g.call_graph["heat2d::HEAT2D_SOLVE"])
        self.assertIn("heat2d::HEAT2D_SOLVE", g.reverse_call_graph["heat2d::HEAT2D_STEP"])

    def test_triage_makefile_ifdef_and_libs_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Taylor-Couette Solver\nSolves cylindrical Navier-Stokes.", encoding="utf-8")
            (root / "Makefile").write_text("CODE ?= STD_CODE\nHDF5IO ?= no\nPROFLIB ?= none\n", encoding="utf-8")
            (root / "papi.c").write_text("void perfon() {}\n", encoding="utf-8")
            (root / "ftimings.f90").write_text("SUBROUTINE ftime()\nEND SUBROUTINE\n", encoding="utf-8")
            (root / "mod_fftw.f90").write_text(
                "MODULE mod_fftw\nCONTAINS\nSUBROUTINE fft_step()\nCALL dfftw_execute_dft_r2c()\nEND SUBROUTINE\nEND MODULE\n",
                encoding="utf-8",
            )
            (root / "mod_timeStep.f90").write_text(
                "MODULE mod_timestep\nUSE mod_fftw\nCONTAINS\nSUBROUTINE step()\n#ifdef TE_CODE\nCALL dgbtrf()\n#endif\nCALL fft_step()\nEND SUBROUTINE\nEND MODULE\n",
                encoding="utf-8",
            )

            g = build_dependency_graph(root)
            self.assertIn("papi.c", g.triage_summary["skip_timer_or_plumbing"])
            self.assertIn("ftimings.f90", g.triage_summary["skip_timer_or_plumbing"])
            self.assertIn("mod_fftw.f90", g.triage_summary["core_physics"])
            self.assertIn("mod_timeStep.f90", g.triage_summary["core_physics"])
            self.assertIn("TE_CODE", g.preprocessor_flags)
            self.assertIn("FFTW3", g.external_libraries)
            self.assertIn("BLAS/LAPACK", g.external_libraries)
            self.assertEqual(g.build_clues["makefile_vars"].get("CODE"), "STD_CODE")


if __name__ == "__main__":
    unittest.main()
