"""Unit tests for tools/check_lesson.py schema validation, privacy sanitizer, and index rebuild."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import check_lesson  # noqa: E402


def _make_card(overrides: dict | None = None) -> dict:
    card = {
        "id": "mpi-reduce-float64-order",
        "languages": ["fortran", "python"],
        "topic": "Floating-point reduction order differences across MPI ranks",
        "symptom": "Bitwise diffs appear in global sums when rank counts change even though physics is unchanged.",
        "root_cause": "Floating-point addition is non-associative, so different tree reduction orders accumulate tiny rounding differences.",
        "rule": "Verify MPI global reductions using calibrated atol/rtol tolerances instead of exact bitwise string equality.",
        "regression_check": "Compare single-rank and multi-rank outputs within numerical tolerance and assert finite norms.",
        "source_pr": "AMO-31",
        "reviewed": True,
    }
    if overrides:
        card.update(overrides)
    return card


def _write_card(path: Path, card: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(card, sort_keys=False), encoding="utf-8")
    return path


def test_repo_seeded_lessons_and_index_pass_cli_and_json(capsys) -> None:
    """All seeded Lesson Cards and knowledge_base/index.json must pass check_lesson.py."""
    code = check_lesson.main(["--json"])
    assert code == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == "1.0"
    assert payload["tool"] == "check_lesson.py"
    assert payload["status"] == "PASS"
    assert payload["data"]["lesson_count"] >= 3
    assert "fortran-one-based-column-major" in payload["data"]["ids"]


def test_valid_7_field_and_9_field_cards_pass(tmp_path: Path, capsys) -> None:
    """A minimal 7-field card and a full 9-field reviewed card both pass single-file validation."""
    minimal = _make_card()
    del minimal["source_pr"]
    del minimal["reviewed"]
    minimal_path = _write_card(tmp_path / "minimal-card.yaml", minimal)
    full_path = _write_card(tmp_path / "full-card.yaml", _make_card({"id": "full-card"}))

    assert check_lesson.main([str(minimal_path), str(full_path), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["data"]["lesson_count"] == 2


def test_missing_fields_invalid_id_and_bad_yaml_fail(tmp_path: Path) -> None:
    """Missing schema fields, non-kebab IDs, filename mismatches, and bad YAML fail with exit 1."""
    missing = _make_card()
    del missing["root_cause"]
    missing_path = _write_card(tmp_path / "missing.yaml", missing)
    assert check_lesson.main([str(missing_path)]) == 1

    bad_id_path = _write_card(tmp_path / "bad_id.yaml", _make_card({"id": "Bad_ID_1"}))
    assert check_lesson.main([str(bad_id_path)]) == 1

    empty_lang_path = _write_card(tmp_path / "empty_langs.yaml", _make_card({"languages": []}))
    assert check_lesson.main([str(empty_lang_path)]) == 1

    lessons_dir = tmp_path / "kb" / "lessons"
    mismatch_path = _write_card(lessons_dir / "wrong-filename.yaml", _make_card())
    assert check_lesson.main([str(mismatch_path)]) == 1

    corrupt = tmp_path / "corrupt.yaml"
    corrupt.write_text("id: broken\ntopic: [unclosed\n", encoding="utf-8")
    assert check_lesson.main([str(corrupt)]) == 1


@pytest.mark.parametrize(
    ("field", "leaky_text"),
    [
        ("symptom", r"Crash happened while opening C:\Users\alice\secret_lab\solver.f90."),
        ("root_cause", r"Build script loaded \\fileserver\group\shared\params.dat."),
        ("symptom", "Binary compiled from D:/work/classified_run/main.c aborted."),
        ("root_cause", "Script read config from /Users/bob/Desktop/private_code/input.yaml."),
        ("symptom", "Failure occurred under /home/hpc_user/project_alpha/run01."),
        ("rule", "Never hardcode cluster scratch paths like /scratch/team_cfd/out.dat."),
        ("symptom", "Environment path ~/private_repo/config.yaml was missing."),
        ("root_cause", "Maintainer alice.researcher@national-lab.org left a debug hook."),
        ("symptom", "CI log printed GitHub token ghp_abcdefghijklmnopqrstuvwxyz123456."),
        ("root_cause", "Client passed OpenAI key sk-proj-abcdefghijklmnopqrstuvwxyz123456."),
        ("symptom", "AWS key AKIAIOSFODNN7EXAMPLE appeared in stderr capture."),
        ("root_cause", "Header leaked Authorization: Bearer supersecrettoken987654321."),
        ("symptom", "Found -----BEGIN RSA PRIVATE KEY----- header in captured log."),
        ("root_cause", "Connector pointed to api_key=top_secret_lab_value_99."),
        ("symptom", "Job failed connecting to internal cluster node at 192.168.10.25."),
        ("root_cause", "Service called private subnet host 10.24.8.15 without firewall access."),
    ],
)
def test_rejects_local_paths_emails_secrets_and_private_hosts(
    tmp_path: Path, capsys, field: str, leaky_text: str
) -> None:
    """Privacy sanitizer must block local paths, emails, secrets, tokens, and internal IPs."""
    card = _make_card({field: leaky_text})
    card_path = _write_card(tmp_path / "leaky.yaml", card)

    assert check_lesson.main([str(card_path), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "FAIL"
    assert payload["exit_code"] == 1


def test_rejects_bundled_and_connector_knowledge_project_identifiers(tmp_path: Path, capsys) -> None:
    """Bundled demo names and connector/knowledge project identifiers must be rejected."""
    demo_path = _write_card(
        tmp_path / "demo_leak.yaml",
        _make_card({"symptom": "The heat1d benchmark diverged when step_heat ran."}),
    )
    assert check_lesson.main([str(demo_path)]) == 1
    capsys.readouterr()

    pilot_path = _write_card(
        tmp_path / "pilot_leak.yaml",
        _make_card({"rule": "Always check nsCouette grid scaling before optimization."}),
    )
    assert check_lesson.main([str(pilot_path)]) == 1
    capsys.readouterr()

    legacy_dir = tmp_path / "legacy_repo"
    legacy_dir.mkdir()
    connector_path = tmp_path / "connector.yaml"
    connector_path.write_text(
        yaml.safe_dump(
            {
                "project": {
                    "name": "acme_cfd",
                    "legacy_language": "fortran",
                    "target_language": "python",
                    "legacy_path": str(legacy_dir),
                    "modern_output_path": "modern_acme",
                },
                "execution": {},
                "verification": {},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    knowledge_path = tmp_path / "knowledge.json"
    knowledge_path.write_text(
        json.dumps(
            {
                "project": "acme_cfd",
                "legacy_language": "fortran",
                "routines": [
                    {
                        "routine_id": "acme_flux_kernel.f90::compute_proprietary_drag",
                        "file": "acme_flux_kernel.f90",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    leaky_proj_card = _write_card(
        tmp_path / "proj_leak.yaml",
        _make_card({"symptom": "Routine compute_proprietary_drag overflowed near wall boundary."}),
    )
    assert (
        check_lesson.main(
            [
                str(leaky_proj_card),
                "--connector",
                str(connector_path),
                "--knowledge",
                str(knowledge_path),
            ]
        )
        == 1
    )
    assert "compute_proprietary_drag" in capsys.readouterr().out

    custom_term_card = _write_card(
        tmp_path / "custom_term.yaml",
        _make_card({"rule": "Always check ClassifiedFlux bounds after boundary update."}),
    )
    assert check_lesson.main([str(custom_term_card), "--project-term", "ClassifiedFlux"]) == 1
    assert "ClassifiedFlux" in capsys.readouterr().out

    clean_fortran_card = _write_card(
        tmp_path / "clean.yaml",
        _make_card({"symptom": "Explicit flux solver overflowed near Fortran boundary stencil."}),
    )
    assert (
        check_lesson.main(
            [
                str(clean_fortran_card),
                "--connector",
                str(connector_path),
                "--knowledge",
                str(knowledge_path),
            ]
        )
        == 0
    )


def test_draft_gate_and_sanitize_out_with_legacy_write_protection(tmp_path: Path, capsys) -> None:
    """Unreviewed cards fail default checks unless --draft is passed; --sanitize-out blocks legacy_path writes."""
    draft_path = _write_card(tmp_path / "draft.yaml", _make_card({"reviewed": False}))
    assert check_lesson.main([str(draft_path)]) == 1
    assert check_lesson.main([str(draft_path), "--draft"]) == 0
    assert check_lesson.main([str(_write_card(tmp_path / "req.yaml", _make_card({"reviewed": None}))), "--require-reviewed"]) == 1
    capsys.readouterr()

    dirty = _write_card(
        tmp_path / "dirty.yaml",
        _make_card(
            {
                "symptom": "Crash reading /home/alice/secret.dat from node 10.1.2.3 by alice@lab.org.",
                "reviewed": False,
            }
        ),
    )
    redacted_out = tmp_path / "redacted.yaml"
    assert check_lesson.main([str(dirty), "--sanitize-out", str(redacted_out)]) == 1
    capsys.readouterr()
    assert redacted_out.is_file()
    redacted_text = redacted_out.read_text(encoding="utf-8")
    assert "/home/alice/secret.dat" not in redacted_text
    assert "alice@lab.org" not in redacted_text
    assert "<LOCAL_PATH>" in redacted_text
    # Unfinished redacted placeholders must still be blocked before joining central brain.
    assert check_lesson.main([str(redacted_out)]) == 1
    capsys.readouterr()

    legacy_dir = tmp_path / "legacy_readonly"
    legacy_dir.mkdir()
    conn_path = tmp_path / "conn.yaml"
    conn_path.write_text(
        yaml.safe_dump(
            {
                "project": {
                    "name": "readonly_test",
                    "legacy_language": "c",
                    "target_language": "python",
                    "legacy_path": str(legacy_dir),
                    "modern_output_path": "modern",
                },
                "execution": {},
                "verification": {},
            }
        ),
        encoding="utf-8",
    )
    assert check_lesson.main([str(dirty), "--connector", str(conn_path), "--sanitize-out", str(legacy_dir / "leak.yaml")]) == 1
    assert "legacy_path" in capsys.readouterr().out


def test_rebuild_index_writes_sorted_index_and_blocks_leaks(tmp_path: Path) -> None:
    """--rebuild-index writes deterministic index.json and never writes if any card fails."""
    kb_dir = tmp_path / "knowledge_base"
    lessons_dir = kb_dir / "lessons"
    index_path = kb_dir / "index.json"

    _write_card(lessons_dir / "zeta-rule.yaml", _make_card({"id": "zeta-rule", "topic": "Zeta tolerance lesson"}))
    _write_card(lessons_dir / "alpha-rule.yaml", _make_card({"id": "alpha-rule", "topic": "Alpha array lesson"}))

    assert check_lesson.main(["--rebuild-index", "--lessons-dir", str(lessons_dir), "--index-path", str(index_path)]) == 0
    assert index_path.is_file()
    index_data = json.loads(index_path.read_text(encoding="utf-8"))
    assert index_data["lesson_count"] == 2
    assert [item["id"] for item in index_data["lessons"]] == ["alpha-rule", "zeta-rule"]

    assert check_lesson.main(["--lessons-dir", str(lessons_dir), "--index-path", str(index_path)]) == 0

    # Add a leaky card; rebuild must fail and keep existing 2-card index intact.
    _write_card(
        lessons_dir / "leaky-rule.yaml",
        _make_card({"id": "leaky-rule", "symptom": "Failed opening /Users/charlie/work/test.f90."}),
    )
    assert check_lesson.main(["--rebuild-index", "--lessons-dir", str(lessons_dir), "--index-path", str(index_path)]) == 1
    unchanged = json.loads(index_path.read_text(encoding="utf-8"))
    assert unchanged["lesson_count"] == 2


def test_usage_errors_return_exit_2_with_json(tmp_path: Path, capsys) -> None:
    """Missing input files and conflicting flags emit USAGE_ERROR JSON with exit code 2."""
    code_missing = check_lesson.main([str(tmp_path / "does-not-exist.yaml"), "--json"])
    assert code_missing == 2
    payload_missing = json.loads(capsys.readouterr().out)
    assert payload_missing["status"] == "USAGE_ERROR"
    assert payload_missing["exit_code"] == 2

    code_conflict = check_lesson.main(["--draft", "--rebuild-index", "--json"])
    assert code_conflict == 2
    payload_conflict = json.loads(capsys.readouterr().out)
    assert payload_conflict["status"] == "USAGE_ERROR"
    assert payload_conflict["exit_code"] == 2
