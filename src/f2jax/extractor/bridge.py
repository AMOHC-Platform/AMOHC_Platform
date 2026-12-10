"""JSON subprocess bridge allowing Antigravity `run_workflow` scripts to execute Step 1."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from f2jax.analyzer import build_dependency_graph
from f2jax.extractor.agent import KnowledgeExtractorAgent
from f2jax.extractor.context_builder import (
    build_unit_extraction_context,
    load_attached_docs,
    select_extraction_units,
)
from f2jax.models import KnowledgeCard, utc_now_iso
from f2jax.storage import DEFAULT_STORAGE_ROOT, LocalJobStorage


def _read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read().strip()
    return json.loads(raw) if raw else {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="f2jax.extractor.bridge")
    parser.add_argument("action")
    parser.add_argument("--storage", default=str(DEFAULT_STORAGE_ROOT))
    args = parser.parse_args(argv)

    payload = _read_stdin_json()
    storage = LocalJobStorage(args.storage)

    if args.action == "ingest_and_build_graph":
        kind = payload.get("kind", "local_path")
        job_id = payload.get("job_id")
        if kind == "git_url":
            job = storage.create_from_git_url(payload["location"], branch=payload.get("branch"), job_id=job_id)
        elif kind == "snippet":
            job = storage.create_from_snippet(payload.get("filename", "snippet.f90"), payload["code"], job_id=job_id)
        else:
            job = storage.create_from_local_path(payload["location"], job_id=job_id)

        for doc in payload.get("docs", []):
            job = storage.attach_doc(job.job_id, doc["filename"], doc["content"])

        dep_graph = build_dependency_graph(storage.source_dir(job.job_id), job_id=job.job_id)
        job.dependency_graph = dep_graph
        job.status = "graph_ready"
        storage.save_job(job)

        active_units, skipped = select_extraction_units(dep_graph)
        active_ids = {u.unit_id for u in active_units}
        waves_filtered = [[uid for uid in w if uid in active_ids] for w in dep_graph.migration_waves]
        waves_filtered = [w for w in waves_filtered if w]

        print(
            json.dumps(
                {
                    "job_id": job.job_id,
                    "storage_path": job.storage_path,
                    "metrics": dep_graph.metrics,
                    "external_libraries": dep_graph.external_libraries,
                    "preprocessor_flags": dep_graph.preprocessor_flags,
                    "skipped_plumbing_files": skipped,
                    "waves": waves_filtered,
                }
            )
        )
        return 0

    if args.action == "build_wave_contexts":
        job = storage.get_job(payload["job_id"])
        assert job is not None and job.dependency_graph is not None
        dep_graph = job.dependency_graph
        wave_index = int(payload["wave_index"])
        unit_ids: list[str] = payload["unit_ids"]
        partial_cards = {
            k: KnowledgeCard.model_validate(v)
            for k, v in payload.get("extracted_cards", {}).items()
        }
        attached_docs = load_attached_docs(storage.docs_dir(job.job_id))
        unit_map = {u.unit_id: u for u in dep_graph.units}

        contexts = [
            build_unit_extraction_context(
                unit_map[uid],
                wave_index=wave_index,
                dep_graph=dep_graph,
                extracted_cards=partial_cards,
                attached_docs=attached_docs,
            )
            for uid in unit_ids
            if uid in unit_map
        ]
        print(json.dumps({"contexts": contexts}))
        return 0

    if args.action == "synthesize_and_save_knowledge":
        job = storage.get_job(payload["job_id"])
        assert job is not None and job.dependency_graph is not None
        dep_graph = job.dependency_graph
        agent_cards_in = payload.get("unit_cards", {})

        # Build baseline knowledge and overlay Antigravity LLM extracted cards
        extractor = KnowledgeExtractorAgent()
        knowledge = extractor.extract_project_knowledge(
            job, dep_graph, docs_dir=storage.docs_dir(job.job_id)
        )
        for uid, raw_card in agent_cards_in.items():
            if uid in knowledge.unit_cards:
                base = knowledge.unit_cards[uid]
                knowledge.unit_cards[uid] = base.model_copy(
                    update={
                        "purpose_plain_english": raw_card.get("purpose_plain_english") or base.purpose_plain_english,
                        "math_and_physics": raw_card.get("math_and_physics") or base.math_and_physics,
                        "edge_cases_and_special_modes": raw_card.get("edge_cases_and_special_modes") or base.edge_cases_and_special_modes,
                        "invariants_and_test_ideas": raw_card.get("invariants_and_test_ideas") or base.invariants_and_test_ideas,
                        "extractor_backend": "AntigravityExtractorAgent(run_workflow)",
                    }
                )
        if payload.get("executive_summary"):
            knowledge.executive_summary = payload["executive_summary"]
        knowledge.extraction_traces.append(
            {
                "timestamp": utc_now_iso(),
                "stage": "antigravity_run_workflow_complete",
                "summary": f"Saved {len(knowledge.unit_cards)} Knowledge Cards extracted via run_workflow.",
            }
        )
        job.knowledge = knowledge
        job.status = "knowledge_ready"
        storage.save_job(job)
        print(
            json.dumps(
                {
                    "job_id": job.job_id,
                    "status": job.status,
                    "executive_summary": knowledge.executive_summary,
                    "card_count": len(knowledge.unit_cards),
                }
            )
        )
        return 0

    raise ValueError(f"Unknown bridge action: {args.action}")


if __name__ == "__main__":
    sys.exit(main())
