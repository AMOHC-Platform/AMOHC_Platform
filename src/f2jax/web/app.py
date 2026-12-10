"""Step 1 FastAPI App: User -> App -> Source Storage -> Dependency Graph -> Extractor Agent."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from f2jax.extractor import KnowledgeExtractorAgent, run_step1_pipeline
from f2jax.storage import DEFAULT_STORAGE_ROOT, LocalJobStorage


STATIC_DIR = Path(__file__).parent / "static"


class DocAttachment(BaseModel):
    filename: str
    content: str


class IngestRequest(BaseModel):
    kind: Literal["git_url", "snippet", "local_path"] = "local_path"
    location: str = "benchmarks"
    branch: Optional[str] = None
    filename: str = "snippet.f90"
    code: str = ""
    docs: list[DocAttachment] = Field(default_factory=list)


def create_app(
    storage_root: str | Path = DEFAULT_STORAGE_ROOT,
    workspace_root: Optional[str | Path] = None,
) -> FastAPI:
    ws_root = Path(workspace_root or Path.cwd()).resolve()
    storage = LocalJobStorage(storage_root=storage_root)
    extractor = KnowledgeExtractorAgent()

    fastapi_app = FastAPI(title="Step 1: Legacy HPC Source Storage & Knowledge Extractor", version="0.1.0")
    fastapi_app.state.storage = storage
    fastapi_app.state.extractor = extractor
    fastapi_app.state.workspace_root = ws_root

    if STATIC_DIR.exists():
        fastapi_app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @fastapi_app.get("/")
    def index():
        return FileResponse(str(STATIC_DIR / "index.html"))

    @fastapi_app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "scope": "step1_storage_graph_extractor",
            "storage_root": str(storage.root),
            "llm_active": extractor.is_llm_active,
        }

    @fastapi_app.get("/api/benchmarks")
    def list_benchmarks() -> dict[str, Any]:
        bench_dir = ws_root / "benchmarks"
        items: list[dict[str, Any]] = []
        if bench_dir.exists():
            items.append({"name": "All 5 Legacy Fortran Benchmarks", "rel_path": "benchmarks"})
            for sub in sorted(bench_dir.iterdir()):
                if sub.is_dir():
                    items.append({"name": sub.name, "rel_path": f"benchmarks/{sub.name}"})
        return {"benchmarks": items}

    @fastapi_app.get("/api/jobs")
    def list_jobs() -> dict[str, Any]:
        return {"jobs": storage.list_jobs()}

    @fastapi_app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        job = storage.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job `{job_id}` not found.")
        return job.model_dump()

    @fastapi_app.post("/api/jobs/ingest")
    def ingest_and_extract(req: IngestRequest) -> dict[str, Any]:
        try:
            if req.kind == "git_url":
                job = storage.create_from_git_url(req.location, branch=req.branch)
            elif req.kind == "snippet":
                if not req.code.strip():
                    raise ValueError("Snippet code cannot be empty.")
                job = storage.create_from_snippet(req.filename, req.code)
            else:
                target = Path(req.location)
                if not target.is_absolute():
                    target = (ws_root / target).resolve()
                job = storage.create_from_local_path(target)

            for doc in req.docs:
                if doc.content.strip():
                    job = storage.attach_doc(job.job_id, doc.filename, doc.content)

            completed = run_step1_pipeline(storage, job.job_id, extractor=extractor)
            return completed.model_dump()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}") from exc

    @fastapi_app.post("/api/jobs/{job_id}/docs")
    def attach_doc_and_reextract(job_id: str, doc: DocAttachment) -> dict[str, Any]:
        try:
            storage.attach_doc(job_id, doc.filename, doc.content)
            updated = run_step1_pipeline(storage, job_id, extractor=extractor)
            return updated.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.get("/api/jobs/{job_id}/files")
    def list_files(job_id: str) -> dict[str, Any]:
        if storage.get_job(job_id) is None:
            raise HTTPException(status_code=404, detail=f"Job `{job_id}` not found.")
        return {"files": storage.list_stored_files(job_id)}

    @fastapi_app.get("/api/jobs/{job_id}/file")
    def read_file(job_id: str, rel_path: str) -> dict[str, Any]:
        try:
            content = storage.read_source_file(job_id, rel_path)
            return {"rel_path": rel_path, "content": content}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: str) -> dict[str, Any]:
        ok = storage.delete_job(job_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Job `{job_id}` not found.")
        return {"deleted": True, "job_id": job_id}

    return fastapi_app


app = create_app()
