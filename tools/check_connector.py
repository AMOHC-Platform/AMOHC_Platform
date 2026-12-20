"""Pre-flight validator for AMOHC codebase connector.yaml configurations."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("FAIL: Missing PyYAML. Install dev dependencies with: pip install -r requirements-dev.txt")
    sys.exit(1)


REQUIRED_PROJECT_STRINGS = (
    "name",
    "legacy_language",
    "target_language",
    "legacy_path",
    "modern_output_path",
    "license",
)
REQUIRED_EXECUTION_STRINGS = (
    "working_dir",
    "legacy_run_cmd",
    "modern_run_cmd",
)
REQUIRED_VERIFICATION_STRINGS = (
    "golden_output_path",
    "actual_output_path",
)


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_valid_number(value: Any) -> bool:
    """Return True for finite int/float values, excluding booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _resolve_path(raw_path: str, base_dir: Path) -> Path:
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else (base_dir / candidate)


def _validate_section_strings(
    section: dict[str, Any],
    section_name: str,
    keys: tuple[str, ...],
    errors: list[str],
) -> None:
    for key in keys:
        if not _is_non_empty_str(section.get(key)):
            errors.append(f"`{section_name}.{key}` must be a non-empty string.")


def validate_connector(
    connector_path: Path,
    base_dir: Path | None = None,
) -> list[str]:
    """Validate a connector.yaml file and return a list of plain-English errors."""
    root = base_dir if base_dir is not None else Path.cwd()
    errors: list[str] = []

    if not connector_path.exists():
        return [f"Connector file not found: {connector_path}"]
    if not connector_path.is_file():
        return [f"Connector path is not a file: {connector_path}"]

    try:
        raw_text = connector_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
    except (OSError, yaml.YAMLError) as exc:
        return [f"Could not parse YAML in {connector_path}: {exc}"]

    if not isinstance(data, dict):
        return [f"Connector file must contain a YAML mapping (dictionary), got {type(data).__name__}."]

    sections: dict[str, dict[str, Any]] = {}
    for section_name in ("project", "execution", "verification"):
        section = data.get(section_name)
        if not isinstance(section, dict):
            errors.append(f"Missing or invalid `{section_name}` section (expected a YAML mapping).")
        else:
            sections[section_name] = section

    if errors:
        return errors

    project = sections["project"]
    execution = sections["execution"]
    verification = sections["verification"]

    _validate_section_strings(project, "project", REQUIRED_PROJECT_STRINGS, errors)
    _validate_section_strings(execution, "execution", REQUIRED_EXECUTION_STRINGS, errors)

    outputs = verification.get("outputs")
    has_multi_outputs = isinstance(outputs, list) and len(outputs) > 0
    if outputs is not None and not isinstance(outputs, list):
        errors.append("`verification.outputs` must be a list of output definitions.")

    if not has_multi_outputs:
        _validate_section_strings(verification, "verification", REQUIRED_VERIFICATION_STRINGS, errors)

    if "env" in execution and execution["env"] is not None:
        env_cfg = execution["env"]
        if not isinstance(env_cfg, dict):
            errors.append("`execution.env` must be a mapping of environment variable names to values.")
        else:
            for env_key, env_val in env_cfg.items():
                if not _is_non_empty_str(env_key):
                    errors.append("`execution.env` keys must be non-empty strings.")
                elif isinstance(env_val, bool) or not isinstance(env_val, (str, int, float)):
                    errors.append(
                        f"`execution.env.{env_key}` must be a string or number."
                    )

    if "submit_cmd" in execution and execution["submit_cmd"] is not None:
        if not isinstance(execution["submit_cmd"], str):
            errors.append("`execution.submit_cmd` must be a string.")

    if "extractor_cmd" in verification and verification["extractor_cmd"] is not None:
        if not isinstance(verification["extractor_cmd"], str):
            errors.append("`verification.extractor_cmd` must be a string.")

    if _is_non_empty_str(project.get("legacy_path")):
        legacy_path = _resolve_path(project["legacy_path"].strip(), root)
        if not legacy_path.exists():
            errors.append(
                f"`project.legacy_path` does not exist: {legacy_path}. "
                "Point it to the untouched legacy source file or directory."
            )

    if project.get("license_confirmed") is not True:
        errors.append(
            "`project.license_confirmed` must be `true` after a human confirms the legacy code's license."
        )

    if project.get("ai_sharing_allowed") is not True:
        errors.append(
            "`project.ai_sharing_allowed` must be `true` after confirming the code may be shared with the AI tool."
        )

    if _is_non_empty_str(execution.get("working_dir")):
        working_dir = _resolve_path(execution["working_dir"].strip(), root)
        if not working_dir.is_dir():
            errors.append(
                f"`execution.working_dir` must be an existing directory: {working_dir}"
            )

    timeout = execution.get("timeout_seconds")
    if not _is_valid_number(timeout) or float(timeout) <= 0:
        errors.append(
            "`execution.timeout_seconds` must be a number greater than 0 (e.g., 30)."
        )

    if _is_non_empty_str(verification.get("golden_output_path")):
        golden_path = _resolve_path(verification["golden_output_path"].strip(), root)
        if not golden_path.is_file():
            errors.append(
                f"`verification.golden_output_path` file not found: {golden_path}. "
                "Run the legacy code first and save its baseline output."
            )

    if has_multi_outputs:
        for idx, entry in enumerate(outputs):
            prefix = f"verification.outputs[{idx}]"
            if not isinstance(entry, dict):
                errors.append(f"`{prefix}` must be a mapping.")
                continue
            for req_key in ("name", "golden_path", "actual_path"):
                if not _is_non_empty_str(entry.get(req_key)):
                    errors.append(f"`{prefix}.{req_key}` is required and cannot be blank.")
            if _is_non_empty_str(entry.get("golden_path")):
                entry_golden = _resolve_path(entry["golden_path"].strip(), root)
                if not entry_golden.is_file():
                    errors.append(
                        f"`{prefix}.golden_path` file not found: {entry_golden}. "
                        "Run the legacy code first and save its baseline output."
                    )
            if "extractor_cmd" in entry and entry["extractor_cmd"] is not None:
                if not isinstance(entry["extractor_cmd"], str):
                    errors.append(f"`{prefix}.extractor_cmd` must be a string.")
            for tol_key in ("atol", "rtol"):
                if tol_key in entry and entry[tol_key] is not None:
                    tol_val = entry[tol_key]
                    if not _is_valid_number(tol_val) or float(tol_val) < 0:
                        errors.append(
                            f"`{prefix}.{tol_key}` must be a non-negative number (e.g., 1.0e-6)."
                        )

    for tol_key in ("atol", "rtol"):
        tol_val = verification.get(tol_key)
        if not _is_valid_number(tol_val) or float(tol_val) < 0:
            errors.append(
                f"`verification.{tol_key}` must be a non-negative number (e.g., 1.0e-6)."
            )

    benchmark_runs = verification.get("benchmark_runs")
    if isinstance(benchmark_runs, bool) or not isinstance(benchmark_runs, int) or benchmark_runs < 1:
        errors.append(
            "`verification.benchmark_runs` must be an integer >= 1 (e.g., 3)."
        )

    return errors


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: python tools/check_connector.py <path/to/connector.yaml>")
        return 1

    connector_path = Path(args[0])
    errors = validate_connector(connector_path)

    if not errors:
        data = yaml.safe_load(connector_path.read_text(encoding="utf-8"))
        project = data["project"]
        print(
            f"PASS: Connector config is valid "
            f"({project['name']}: {project['legacy_language']} -> {project['target_language']})."
        )
        return 0

    print(f"FAIL: Connector validation failed for {connector_path} ({len(errors)} issue(s)):")
    for idx, err in enumerate(errors, start=1):
        print(f"  {idx}. {err}")

    if "_template" in connector_path.parts:
        print(
            "\nTip: You checked the blank starter template. Copy it to "
            "`connectors/<your_project>/connector.yaml` and fill in your project fields."
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
