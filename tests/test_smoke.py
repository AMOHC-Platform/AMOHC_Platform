"""Starter smoke tests to confirm pytest, PyYAML, NumPy, and repo helpers work."""

import sys
from pathlib import Path

import numpy as np
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.verify import extract_numbers  # noqa: E402


def test_connector_template_parses() -> None:
    """The starter connector template should parse into the expected sections and keys."""
    template_path = REPO_ROOT / "connectors" / "_template" / "connector.yaml"
    data = yaml.safe_load(template_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert {"project", "execution", "verification"}.issubset(data.keys())
    assert {
        "name",
        "legacy_language",
        "target_language",
        "legacy_path",
        "modern_output_path",
        "license",
        "license_confirmed",
        "ai_sharing_allowed",
    }.issubset(data["project"].keys())
    assert {
        "working_dir",
        "legacy_build_cmd",
        "legacy_run_cmd",
        "modern_build_cmd",
        "modern_run_cmd",
        "submit_cmd",
        "timeout_seconds",
    }.issubset(data["execution"].keys())
    assert {
        "golden_output_path",
        "actual_output_path",
        "extractor_cmd",
        "atol",
        "rtol",
        "benchmark_runs",
    }.issubset(data["verification"].keys())
    assert isinstance(data["verification"]["atol"], float)
    assert isinstance(data["verification"]["rtol"], float)


def test_extract_numbers_parses_floats_and_scientific_notation() -> None:
    """The verifier helper should extract integers, floats, and scientific notation."""
    values = extract_numbers("step=1 temp=0.50 delta=-2.5e-4")
    assert np.allclose(values, [1.0, 0.5, -2.5e-4])
