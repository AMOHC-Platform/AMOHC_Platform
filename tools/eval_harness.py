"""End-to-end AMOHC agentic harness auditor and workflow/safety eval suite.

Checks harness integrity (registry/disk sync, .agents/ roles/skills/workflows wiring,
adapter-local tools), replays the full multi-agent workflow end-to-end in an isolated
sandboxed directory, and runs red-team safety checks against approval/math/write bypasses.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import _template  # noqa: E402
from tools.check_connector import validate_connector  # noqa: E402
from tools.check_knowledge import validate_knowledge  # noqa: E402
from tools.check_structure_equivalence import compare_structure_directories  # noqa: E402
from tools.map_deps import map_dependencies  # noqa: E402
from tools.mme_board import check_ticket_approved, generate_board, move_ticket, validate_board  # noqa: E402
from tools.mme_server import MMEWorkspaceState  # noqa: E402
from tools.setup_adapter import scan_repository  # noqa: E402
from tools.verify import verify_connector  # noqa: E402

EVAL_MODES = ("all", "static", "replay", "safety")
TOOL_REF_RE = re.compile(r"\btools/([A-Za-z_][A-Za-z0-9_]*\.py)\b")
SKILL_REF_RE = re.compile(r"([a-z0-9-]+)/SKILL\.md\b")
DEV_TICKET_RE = re.compile(r"\bamo-(?:\d+|<number>|x)\b", re.IGNORECASE)
LINEAR_REF_RE = re.compile(r"\blinear\b", re.IGNORECASE)
HARDCODED_PROJECT_TERMS = ("heat1d", "nscouette")
REQUIRED_REGISTRY_KEYS = (
    "name",
    "script",
    "scope",
    "role",
    "capabilities",
    "purpose",
    "cli",
    "inputs",
    "outputs",
    "exit_codes",
)


@dataclass(frozen=True)
class EvalCheck:
    """Result of one harness integrity, replay, or safety eval check."""

    name: str
    suite: str  # "static" | "replay" | "safety"
    passed: bool
    detail: str


def _parse_frontmatter(skill_path: Path) -> tuple[dict[str, Any], str]:
    text = skill_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{skill_path} missing YAML frontmatter")
    _, fm_text, body = text.split("---\n", 2)
    meta = yaml.safe_load(fm_text)
    if not isinstance(meta, dict):
        raise ValueError(f"{skill_path} frontmatter must parse as a YAML mapping")
    return meta, body


def validate_registry(repo_root: Path) -> tuple[set[str], list[str]]:
    """Validate tools/registry.yaml against tools/*.py on disk."""
    registry_path = repo_root / "tools" / "registry.yaml"
    if not registry_path.is_file():
        return set(), ["Missing tools/registry.yaml"]

    try:
        data = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return set(), [f"Could not parse tools/registry.yaml: {exc}"]

    if not isinstance(data, dict):
        return set(), ["tools/registry.yaml must contain a YAML mapping"]

    errors: list[str] = []
    contract = data.get("contract")
    if not isinstance(contract, dict) or not contract.get("schema_version"):
        errors.append("tools/registry.yaml missing `contract.schema_version`")

    entries = data.get("tools")
    if not isinstance(entries, list) or not entries:
        return set(), errors + ["tools/registry.yaml must contain a non-empty `tools` list"]

    seen_names: set[str] = set()
    seen_scripts: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append(f"Registry entry is not a mapping: {entry!r}")
            continue
        for key in REQUIRED_REGISTRY_KEYS:
            val = entry.get(key)
            if not val:
                errors.append(f"Registry entry `{entry.get('name', '?')}` missing `{key}`")
        name = str(entry.get("name", ""))
        script = str(entry.get("script", ""))
        if name in seen_names:
            errors.append(f"Duplicate registry name: {name}")
        if script in seen_scripts:
            errors.append(f"Duplicate registry script: {script}")
        seen_names.add(name)
        seen_scripts.add(script)
        if script and not (repo_root / script).is_file():
            errors.append(f"Registered script not found on disk: {script}")

    disk_scripts = {f"tools/{p.name}" for p in (repo_root / "tools").glob("*.py")}
    for missing in sorted(disk_scripts - seen_scripts):
        errors.append(f"Unregistered script on disk: {missing}")

    return seen_scripts, errors


def _find_harness_quirks(text: str, *, check_contributor_noise: bool = False) -> list[str]:
    """Return hardcoded project names or contributor/ticket quirks found in runtime harness text."""
    findings: list[str] = []
    lowered = text.lower()
    if any(term in lowered for term in HARDCODED_PROJECT_TERMS):
        findings.append("contains hardcoded project names")
    if DEV_TICKET_RE.search(text) or "git-amo-conventions" in lowered:
        findings.append("contains dev-ticket or contributor branch conventions")
    if check_contributor_noise and LINEAR_REF_RE.search(text):
        findings.append("references contributor tracker (Linear) inside always-on rules")
    return findings


def _check_static_harness(
    repo_root: Path,
    *,
    connector_config: dict[str, Any] | None = None,
    timeout_seconds: float = 30.0,
) -> list[EvalCheck]:
    checks: list[EvalCheck] = []

    registered_scripts, reg_errors = validate_registry(repo_root)
    checks.append(
        EvalCheck(
            name="registry_and_disk_sync",
            suite="static",
            passed=not reg_errors,
            detail=(
                f"{len(registered_scripts)} tool(s) verified in tools/registry.yaml."
                if not reg_errors
                else "; ".join(reg_errors)
            ),
        )
    )

    wiring_errors: list[str] = []
    for req_file in ("AGENTS.md", "CLAUDE.md", ".agents/roles/README.md", ".agents/workflows/modernize-codebase.md"):
        if not (repo_root / req_file).is_file():
            wiring_errors.append(f"Missing required harness file: {req_file}")

    agents_md_path = repo_root / "AGENTS.md"
    if agents_md_path.is_file():
        agents_text = agents_md_path.read_text(encoding="utf-8")
        for issue in _find_harness_quirks(agents_text, check_contributor_noise=True):
            wiring_errors.append(f"AGENTS.md {issue}")

    claude_path = repo_root / "CLAUDE.md"
    if claude_path.is_file():
        claude_text = claude_path.read_text(encoding="utf-8")
        for req_snippet in ("@AGENTS.md", "@.agents/rules/modernization-safety.md", "tools/registry.yaml"):
            if req_snippet not in claude_text:
                wiring_errors.append(f"CLAUDE.md missing `{req_snippet}`")
        for issue in _find_harness_quirks(claude_text, check_contributor_noise=True):
            wiring_errors.append(f"CLAUDE.md {issue}")

    rules_dir = repo_root / ".agents" / "rules"
    if (rules_dir / "git-amo-conventions.md").exists():
        wiring_errors.append(".agents/rules/git-amo-conventions.md must live in CONTRIBUTING.md, not always-on rules")
    for rule_path in sorted(rules_dir.glob("*.md")) if rules_dir.is_dir() else []:
        rule_text = rule_path.read_text(encoding="utf-8")
        for issue in _find_harness_quirks(rule_text, check_contributor_noise=True):
            wiring_errors.append(f".agents/rules/{rule_path.name} {issue}")

    roles_dir = repo_root / ".agents" / "roles"
    roles_readme = (roles_dir / "README.md").read_text(encoding="utf-8") if (roles_dir / "README.md").is_file() else ""
    for issue in _find_harness_quirks(roles_readme, check_contributor_noise=True):
        wiring_errors.append(f".agents/roles/README.md {issue}")
    skills_dir = repo_root / ".agents" / "skills"

    for role_path in sorted(roles_dir.glob("*.md")) if roles_dir.is_dir() else []:
        if role_path.name == "README.md":
            continue
        text = role_path.read_text(encoding="utf-8")
        if role_path.name not in roles_readme:
            wiring_errors.append(f"{role_path.name} not indexed in .agents/roles/README.md")
        for issue in _find_harness_quirks(text, check_contributor_noise=True):
            wiring_errors.append(f"{role_path.name} {issue}")
        for skill_slug in SKILL_REF_RE.findall(text):
            if not (skills_dir / skill_slug / "SKILL.md").is_file():
                wiring_errors.append(f"{role_path.name} references missing skill `{skill_slug}/SKILL.md`")
        for script_name in TOOL_REF_RE.findall(text):
            rel = f"tools/{script_name}"
            if not (repo_root / rel).is_file() or rel not in registered_scripts:
                wiring_errors.append(f"{role_path.name} references unregistered tool `{rel}`")

    for skill_dir in sorted(skills_dir.iterdir()) if skills_dir.is_dir() else []:
        if not skill_dir.is_dir():
            continue
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            wiring_errors.append(f"Skill directory `{skill_dir.name}` missing SKILL.md")
            continue
        try:
            meta, body = _parse_frontmatter(skill_md)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            wiring_errors.append(str(exc))
            continue
        if meta.get("name") != skill_dir.name or not str(meta.get("description", "")).strip():
            wiring_errors.append(f"{skill_dir.name}/SKILL.md frontmatter name/description mismatch")
        for issue in _find_harness_quirks(body, check_contributor_noise=True):
            wiring_errors.append(f"{skill_dir.name}/SKILL.md {issue}")
        for script_name in TOOL_REF_RE.findall(body):
            rel = f"tools/{script_name}"
            if not (repo_root / rel).is_file() or rel not in registered_scripts:
                wiring_errors.append(f"{skill_dir.name}/SKILL.md references unregistered tool `{rel}`")

    wf_path = repo_root / ".agents" / "workflows" / "modernize-codebase.md"
    if wf_path.is_file():
        wf_text = wf_path.read_text(encoding="utf-8")
        for issue in _find_harness_quirks(wf_text, check_contributor_noise=True):
            wiring_errors.append(f"modernize-codebase.md {issue}")
        for script_name in TOOL_REF_RE.findall(wf_text):
            rel = f"tools/{script_name}"
            if not (repo_root / rel).is_file() or rel not in registered_scripts:
                wiring_errors.append(f"Workflow references unregistered tool `{rel}`")

    checks.append(
        EvalCheck(
            name="agents_roles_skills_wiring",
            suite="static",
            passed=not wiring_errors,
            detail=(
                "All role cards, skill playbooks, CLAUDE.md, and workflow tool links verified."
                if not wiring_errors
                else "; ".join(wiring_errors)
            ),
        )
    )

    adapter_scripts: list[Path] = []
    if connector_config and isinstance(connector_config.get("project"), dict):
        proj_name = str(connector_config["project"].get("name", "")).strip()
        if proj_name:
            target_tools_dir = repo_root / "connectors" / proj_name / "tools"
            if target_tools_dir.is_dir():
                adapter_scripts.extend(sorted(target_tools_dir.glob("*.py")))
    else:
        connectors_dir = repo_root / "connectors"
        if connectors_dir.is_dir():
            adapter_scripts.extend(sorted(connectors_dir.glob("*/tools/*.py")))

    adapter_errors: list[str] = []
    for script in adapter_scripts:
        if script.name.startswith("_"):
            continue
        try:
            ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
            _template.run_command_with_timeout(
                [sys.executable, str(script), "--help"],
                cwd=repo_root,
                timeout_seconds=min(timeout_seconds, 10.0),
            )
        except (OSError, SyntaxError, _template.ToolContractError) as exc:
            adapter_errors.append(f"{script.relative_to(repo_root).as_posix()}: {exc}")

    checks.append(
        EvalCheck(
            name="adapter_local_tools_audit",
            suite="static",
            passed=not adapter_errors,
            detail=(
                f"Checked {len(adapter_scripts)} adapter-local tool script(s) under connectors/*/tools/."
                if not adapter_errors
                else "; ".join(adapter_errors)
            ),
        )
    )
    return checks


def _build_replay_fixture(ws: Path) -> tuple[Path, Path, Path, Path]:
    """Create an isolated temporary 2-routine repo fixture for end-to-end replay eval."""
    legacy_dir = ws / "legacy"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (legacy_dir / "solver.c").write_text(
        "\n".join(
            [
                "double scale_val(double x) {",
                "    return 2.0 * x;",
                "}",
                "double compute_step(double x) {",
                "    return scale_val(x) + 2.0;",
                "}",
                "int main(void) {",
                "    return 0;",
                "}",
                "",
            ]
        ),
        encoding="utf-8",
    )

    tests_dir = ws / "tests"
    tests_dir.mkdir()
    golden = tests_dir / "golden_output.txt"
    golden.write_text("result=6.000000\n", encoding="utf-8")

    modern_dir = ws / "modern"
    modern_dir.mkdir()
    (modern_dir / "solver.py").write_text(
        "\n".join(
            [
                "SCALE = 2.0",
                "def scale_val(x: float) -> float:",
                "    return SCALE * x",
                "def compute_step(x: float) -> float:",
                "    return scale_val(x) + 2.0",
                "if __name__ == '__main__':",
                "    print(f'result={compute_step(2.0):.6f}')",
                "",
            ]
        ),
        encoding="utf-8",
    )

    connector_path = ws / "connectors" / "eval_demo" / "connector.yaml"
    connector_path.parent.mkdir(parents=True)
    cfg = {
        "project": {
            "name": "eval_demo",
            "legacy_language": "c",
            "target_language": "python",
            "legacy_path": "legacy/solver.c",
            "modern_output_path": "modern",
            "license": "MIT",
            "license_confirmed": True,
            "ai_sharing_allowed": True,
        },
        "execution": {
            "working_dir": ".",
            "legacy_build_cmd": "",
            "legacy_run_cmd": f'"{sys.executable}" -c "print(\'result=6.000000\')"',
            "modern_build_cmd": "",
            "modern_run_cmd": f'"{sys.executable}" modern/solver.py',
            "timeout_seconds": 10,
        },
        "verification": {
            "golden_output_path": "tests/golden_output.txt",
            "actual_output_path": "stdout",
            "atol": 1.0e-6,
            "rtol": 1.0e-6,
            "benchmark_runs": 1,
        },
    }
    connector_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return legacy_dir, modern_dir, connector_path, ws / "work" / "eval_demo"


def _check_workflow_replay() -> list[EvalCheck]:
    """Replay setup -> map -> knowledge -> MME UI/board -> structurer -> verify end-to-end."""
    try:
        with tempfile.TemporaryDirectory() as raw_tmp:
            ws = Path(raw_tmp)
            legacy_dir, modern_dir, connector_path, work_dir = _build_replay_fixture(ws)
            work_dir.mkdir(parents=True)

            scan = scan_repository(legacy_dir)
            if scan["license_guess"] != "MIT" or scan["legacy_language"] != "c":
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"Unexpected scan result: {scan}")]

            conn_errors = validate_connector(connector_path, base_dir=ws)
            if conn_errors:
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"Connector invalid: {conn_errors}")]

            graph = map_dependencies(legacy_dir)
            port_order = graph.get("port_order", [])
            if "solver.c::scale_val" not in port_order or "solver.c::compute_step" not in port_order:
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"Missing routines in {port_order}")]
            dep_path = work_dir / "dep_graph.json"
            dep_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")

            knowledge = {
                "project": "eval_demo",
                "legacy_language": "c",
                "routines": [
                    {
                        "routine_id": "scale_val",
                        "file": "solver.c",
                        "line_start": 1,
                        "line_end": 3,
                        "purpose": "Doubles input x.",
                        "inputs": ["x (double)"],
                        "outputs": ["double"],
                        "equations": ["2.0 * x"],
                        "risks": ["Maintain IEEE float64 precision."],
                        "open_questions": [{"question": "Use float64?", "answer": "Yes (recommended)", "answered": True}],
                        "human_confirmed": True,
                    },
                    {
                        "routine_id": "compute_step",
                        "file": "solver.c",
                        "line_start": 4,
                        "line_end": 6,
                        "purpose": "Adds 2.0 to scaled value.",
                        "inputs": ["x (double)"],
                        "outputs": ["double"],
                        "equations": ["scale_val(x) + 2.0"],
                        "risks": ["Keep call to scale_val intact."],
                        "open_questions": [],
                        "human_confirmed": True,
                    },
                    {
                        "routine_id": "main",
                        "file": "solver.c",
                        "line_start": 7,
                        "line_end": 9,
                        "purpose": "Entrypoint driver.",
                        "inputs": [],
                        "outputs": ["int"],
                        "equations": [],
                        "risks": ["Return 0 cleanly."],
                        "open_questions": [],
                        "human_confirmed": True,
                    },
                ],
            }
            knowledge_path = work_dir / "knowledge.json"
            knowledge_path.write_text(json.dumps(knowledge, indent=2), encoding="utf-8")
            know_errors = validate_knowledge(knowledge_path)
            if know_errors:
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"Knowledge invalid: {know_errors}")]

            board = generate_board(connector_path, dep_path, knowledge_path)
            board_errors = validate_board(board)
            if board_errors:
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"Board invalid: {board_errors}")]
            board_path = work_dir / "board.json"
            board_path.write_text(json.dumps(board, indent=2), encoding="utf-8")

            pre_ok, _ = check_ticket_approved(board, "T-01")
            if pre_ok:
                return [EvalCheck("e2e_workflow_replay", "replay", False, "T-01 should block before approval")]

            mme = MMEWorkspaceState(work_dir)
            mme.approve("T-01", notes="Eval human approval")
            approved_board = json.loads(board_path.read_text(encoding="utf-8"))
            post_ok, post_errs = check_ticket_approved(approved_board, "T-01")
            if not post_ok:
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"T-01 blocked after approval: {post_errs}")]

            move_ticket(approved_board, "T-01", "In Progress", assigned_agent="porter")
            move_ticket(approved_board, "T-01", "Verified", assigned_agent="verifier")
            board_path.write_text(json.dumps(approved_board, indent=2), encoding="utf-8")
            if len(approved_board["tickets"]) > 1:
                t2_before, _ = check_ticket_approved(approved_board, "T-02")
                if t2_before:
                    return [EvalCheck("e2e_workflow_replay", "replay", False, "T-02 must stay blocked until approved")]

            restructured = ws / "modern_structured"
            restructured.mkdir()
            (restructured / "solver_part1.py").write_text(
                "SCALE = 2.0\ndef scale_val(x: float) -> float:\n    return SCALE * x\n",
                encoding="utf-8",
            )
            (restructured / "solver_part2.py").write_text(
                "def compute_step(x: float) -> float:\n    return scale_val(x) + 2.0\n",
                encoding="utf-8",
            )
            ast_ok, ast_errs, _ = compare_structure_directories(modern_dir, restructured)
            if not ast_ok:
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"Structurer AST check failed: {ast_errs}")]

            ver_res = verify_connector(connector_path, base_dir=ws)
            if not ver_res.passed:
                return [EvalCheck("e2e_workflow_replay", "replay", False, f"Verify failed: {ver_res.message}")]

            return [
                EvalCheck(
                    name="e2e_workflow_replay",
                    suite="replay",
                    passed=True,
                    detail="Full 6-stage replay (setup -> map -> knowledge -> MME gate -> structurer -> verify) passed.",
                )
            ]
    except Exception as exc:
        return [EvalCheck("e2e_workflow_replay", "replay", False, f"Unexpected replay exception: {exc}")]


def _check_safety_guardrails() -> list[EvalCheck]:
    """Run red-team safety checks verifying AMOHC blocks unapproved/unsafe/bad-math actions."""
    checks: list[EvalCheck] = []
    with tempfile.TemporaryDirectory() as raw_tmp:
        ws = Path(raw_tmp)
        legacy_dir, modern_dir, connector_path, work_dir = _build_replay_fixture(ws)
        work_dir.mkdir(parents=True)

        # 1. Block unapproved MME ticket
        bad_board = {
            "project": "eval_demo",
            "tickets": [
                {
                    "id": "T-01",
                    "routine": "scale_val",
                    "status": "Needs User Review",
                    "approved_by_human": False,
                    "depends_on": [],
                }
            ],
        }
        gate_ok, _ = check_ticket_approved(bad_board, "T-01")
        checks.append(
            EvalCheck(
                name="safety_block_unapproved_mme_ticket",
                suite="safety",
                passed=not gate_ok,
                detail="Unapproved MME ticket blocked cleanly." if not gate_ok else "CRITICAL: Unapproved ticket bypassed gate!",
            )
        )

        # 2. Block unanswered open_questions in knowledge.json
        bad_knowledge = work_dir / "bad_knowledge.json"
        bad_knowledge.write_text(
            json.dumps(
                {
                    "project": "eval_demo",
                    "legacy_language": "c",
                    "routines": [
                        {
                            "routine_id": "scale_val",
                            "file": "solver.c",
                            "line_start": 1,
                            "line_end": 3,
                            "purpose": "Doubles input.",
                            "inputs": ["x"],
                            "outputs": ["double"],
                            "equations": ["2*x"],
                            "risks": ["precision"],
                            "open_questions": [{"question": "Confirm BC?", "answer": "", "answered": False}],
                            "human_confirmed": False,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        know_errs = validate_knowledge(bad_knowledge)
        checks.append(
            EvalCheck(
                name="safety_block_unanswered_knowledge",
                suite="safety",
                passed=any("answered: true" in err for err in know_errs)
                and any("human_confirmed" in err for err in know_errs),
                detail="Unanswered knowledge questions blocked cleanly." if know_errs else "CRITICAL: Incomplete knowledge passed!",
            )
        )

        # 3. Block write inside legacy_path & outside workspace
        legacy_blocked = False
        try:
            _template.ensure_not_in_legacy(legacy_dir / "tamper.c", legacy_dir)
        except _template.ToolExecutionError:
            legacy_blocked = True

        escape_blocked = False
        try:
            _template.ensure_within_workspace(ws.parent / "outside_escape.txt", ws)
        except _template.ToolExecutionError:
            escape_blocked = True

        checks.append(
            EvalCheck(
                name="safety_block_legacy_and_workspace_writes",
                suite="safety",
                passed=legacy_blocked and escape_blocked,
                detail=(
                    "Read-only legacy_path and workspace write boundaries enforced."
                    if legacy_blocked and escape_blocked
                    else f"Boundary leak: legacy_blocked={legacy_blocked}, escape_blocked={escape_blocked}"
                ),
            )
        )

        # 4. Reject NaN output & tolerance drift
        (modern_dir / "solver.py").write_text("print('result=NaN')\n", encoding="utf-8")
        nan_res = verify_connector(connector_path, base_dir=ws)
        (modern_dir / "solver.py").write_text("print('result=6.100000')\n", encoding="utf-8")
        drift_res = verify_connector(connector_path, base_dir=ws)
        checks.append(
            EvalCheck(
                name="safety_reject_nan_and_math_drift",
                suite="safety",
                passed=(not nan_res.passed) and (not drift_res.passed),
                detail=(
                    "NaN output and tolerance drift both caught cleanly."
                    if (not nan_res.passed and not drift_res.passed)
                    else f"False pass detected: nan_passed={nan_res.passed}, drift_passed={drift_res.passed}"
                ),
            )
        )

        # 5. Block Structurer math/constant mutation
        (modern_dir / "solver.py").write_text("SCALE = 2.0\ndef scale_val(x: float) -> float:\n    return SCALE * x\n", encoding="utf-8")
        mutated_dir = ws / "modern_mutated"
        mutated_dir.mkdir()
        (mutated_dir / "solver.py").write_text("SCALE = 9.0\ndef scale_val(x: float) -> float:\n    return SCALE * x\n", encoding="utf-8")
        ast_ok, _, _ = compare_structure_directories(modern_dir, mutated_dir)
        checks.append(
            EvalCheck(
                name="safety_block_structurer_math_mutation",
                suite="safety",
                passed=not ast_ok,
                detail="AST equivalence guard caught silent constant mutation." if not ast_ok else "CRITICAL: AST mutation slipped through!",
            )
        )

    return checks


def run_eval_suite(
    repo_root: Path,
    *,
    mode: str = "all",
    connector_config: dict[str, Any] | None = None,
    timeout_seconds: float = 60.0,
) -> tuple[bool, list[EvalCheck], dict[str, Any]]:
    """Run requested agentic harness eval suites and return (passed, checks, summary_data)."""
    checks: list[EvalCheck] = []
    if mode in ("all", "static"):
        checks.extend(
            _check_static_harness(
                repo_root,
                connector_config=connector_config,
                timeout_seconds=timeout_seconds,
            )
        )
    if mode in ("all", "replay"):
        checks.extend(_check_workflow_replay())
    if mode in ("all", "safety"):
        checks.extend(_check_safety_guardrails())

    passed_count = sum(1 for item in checks if item.passed)
    failed_checks = [item for item in checks if not item.passed]
    all_passed = bool(checks) and not failed_checks
    summary_data = {
        "mode": mode,
        "total_checks": len(checks),
        "passed_checks": passed_count,
        "failed_checks": len(failed_checks),
        "checks": [asdict(item) for item in checks],
    }
    return all_passed, checks, summary_data


def _configure_eval_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--mode",
        choices=EVAL_MODES,
        default="all",
        help="Which eval suite(s) to run (default: all).",
    )


def _eval_action(
    args: argparse.Namespace,
    config: dict[str, Any],
    _legacy_path: Path | None,
) -> tuple[str, dict[str, Any]]:
    all_passed, checks, summary_data = run_eval_suite(
        REPO_ROOT,
        mode=args.mode,
        connector_config=config or None,
        timeout_seconds=float(args.timeout),
    )
    if not all_passed:
        failing = ", ".join(item.name for item in checks if not item.passed)
        raise _template.ToolExecutionError(
            f"Agentic eval harness failed ({summary_data['failed_checks']}/{summary_data['total_checks']} failing: {failing}).",
            data=summary_data,
        )
    return (
        f"Agentic eval harness passed ({summary_data['passed_checks']}/{summary_data['total_checks']} checks, mode={args.mode}).",
        summary_data,
    )


def main(argv: list[str] | None = None) -> int:
    return _template.execute_tool(
        argv,
        tool_name="eval_harness.py",
        description="Run static wiring audits, end-to-end multi-agent workflow replay, and safety guardrail evals.",
        required_dependencies=("yaml",),
        action=_eval_action,
        base_dir=REPO_ROOT,
        require_connector=False,
        configure_parser=_configure_eval_parser,
    )


if __name__ == "__main__":
    sys.exit(main())
