"""Antigravity `run_workflow` for Step 1 ONLY: Storage -> $0 Dependency Graph -> Wave-Guided Extractor Agent."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path


ROOT = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
SRC_DIR = ROOT / "src"
STORAGE_DIR = str((ROOT / "storage").resolve())


def _find_python() -> str:
    candidates: list[str] = []
    for name in ("python", "python3"):
        found = shutil.which(name)
        if found and found not in candidates:
            candidates.append(found)
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        for p in sorted(Path(local_app, "Programs", "Python").glob("Python*/python.exe"), reverse=True):
            candidates.append(str(p))
    for exe in candidates:
        try:
            chk = subprocess.run([exe, "-c", "import pydantic, fastapi"], capture_output=True, timeout=15)
            if chk.returncode == 0:
                return exe
        except Exception:
            continue
    raise RuntimeError(f"Could not find Python with pydantic installed among: {candidates}")


PY_EXE = _find_python()


async def bridge(action: str, payload: dict) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_DIR)
    proc = await asyncio.create_subprocess_exec(
        PY_EXE,
        "-m",
        "f2jax.extractor.bridge",
        action,
        "--storage",
        STORAGE_DIR,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        cwd=str(ROOT),
    )
    out_b, err_b = await proc.communicate(json.dumps(payload).encode("utf-8"))
    if proc.returncode != 0:
        raise RuntimeError(f"bridge `{action}` failed: {err_b.decode('utf-8', 'replace')}")
    return json.loads(out_b.decode("utf-8"))


phase("1. Store Legacy Source & Build $0 Dependency Graph")
kind = args.get("kind", "local_path")
location = args.get("location", "benchmarks")
if kind == "local_path" and not Path(location).is_absolute():
    location = str((ROOT / location).resolve())

init_res = await bridge(
    "ingest_and_build_graph",
    {
        "kind": kind,
        "location": location,
        "branch": args.get("branch"),
        "filename": args.get("filename", "snippet.f90"),
        "code": args.get("code", ""),
    },
)
job_id = init_res["job_id"]
waves = init_res["waves"]
log(
    f"Job `{job_id}` stored at `{init_res['storage_path']}` | "
    f"Files={init_res['metrics']['total_files']} | "
    f"Skipped plumbing={len(init_res['skipped_plumbing_files'])} | "
    f"Waves={len(waves)}"
)

phase("2. Wave-Guided Extractor Agent (Dependency Graph + Docs -> Knowledge Cards)")
max_ai_units = int(args.get("max_ai_units", 20))
model_tier = args.get("model_tier", "flash")

card_schema = {
    "type": "object",
    "properties": {
        "unit_id": {"type": "string"},
        "purpose_plain_english": {"type": "string"},
        "math_and_physics": {"type": "string"},
        "edge_cases_and_special_modes": {"type": "array", "items": {"type": "string"}},
        "invariants_and_test_ideas": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "unit_id",
        "purpose_plain_english",
        "math_and_physics",
        "edge_cases_and_special_modes",
        "invariants_and_test_ideas",
    ],
}

extracted_cards: dict[str, dict] = {}
ai_count = 0

async def extract_one(ctx: dict) -> tuple[str, dict]:
    prompt = (
        "You are the Step-1 Extractor Agent.\n"
        "Look at this unit's Dependency Graph neighbors, already-extracted callee summaries, "
        "build/preprocessor flags, attached docs, and its bounded source slice.\n"
        f"Context:\n{json.dumps(ctx, indent=2)}\n\n"
        "Extract clear plain-English purpose, math/physics summary, edge cases, and test invariant ideas."
    )
    res = await agent(
        prompt=prompt,
        schema=card_schema,
        role=f"Extractor: {ctx['name']}",
        model=model_tier,
    )
    return ctx["unit_id"], res

for w_idx, wave in enumerate(waves):
    remaining = max(0, max_ai_units - ai_count)
    if remaining == 0:
        break
    slice_ids = wave[:remaining]
    ai_count += len(slice_ids)

    ctx_res = await bridge(
        "build_wave_contexts",
        {"job_id": job_id, "wave_index": w_idx, "unit_ids": slice_ids, "extracted_cards": extracted_cards},
    )
    wave_cards = await parallel(ctx_res["contexts"], extract_one)
    for uid, card in wave_cards:
        extracted_cards[uid] = card
    log(f"Wave {w_idx}: extracted {len(wave_cards)} Knowledge Card(s) via Extractor Agent.")

phase("3. Save Complete Project Knowledge Bundle")
saved = await bridge(
    "synthesize_and_save_knowledge",
    {"job_id": job_id, "unit_cards": extracted_cards},
)
print(json.dumps(saved, indent=2))
