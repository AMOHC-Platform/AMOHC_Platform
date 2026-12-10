---
name: fortran-step1-extractor
description: >-
  Execute Step 1 only: ingest legacy Fortran source (GitLab URL, snippet, or local path)
  into Storage, build the $0 Dependency Graph & triage, and run the wave-guided
  Extractor Agent to produce Knowledge Cards.
---

# Step 1: Source Storage -> Dependency Graph -> Extractor Agent

Use this skill for Step 1 knowledge extraction (out of scope: downstream translation or benchmarking).

1. Run [step1_extract_workflow.py](../../workflows/step1_extract_workflow.py) with `run_workflow`.
2. Pass `Args={"kind": "git_url" | "local_path" | "snippet", "location": "<url_or_path>"}`.
3. Inspect the saved `ProjectKnowledge` inside `storage/jobs/<job_id>/artifacts/job_manifest.json` or via the Step 1 Web UI (`python -m f2jax.cli serve`).
