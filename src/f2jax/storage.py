"""Step 1 Storage Layer: Swappable `SourceStorage` interface + `LocalJobStorage` dump manager.

Handles cloning GitLab/GitHub URLs (`git clone --depth 1`), storing pasted snippets,
copying local directories, attaching external docs/notes, and persisting job state in SQLite.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import contextmanager
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Any, Iterator, Optional

from f2jax.models import SourceOrigin, Step1JobState, utc_now_iso


DEFAULT_STORAGE_ROOT = Path("storage")
_SKIP_COPY_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "storage"}


class SourceStorage(ABC):
    """Abstract storage interface so local disk dumps can swap cleanly to S3/MinIO later."""

    @abstractmethod
    def create_from_git_url(
        self, url: str, branch: Optional[str] = None, job_id: Optional[str] = None
    ) -> Step1JobState: ...

    @abstractmethod
    def create_from_snippet(
        self, filename: str, code: str, job_id: Optional[str] = None
    ) -> Step1JobState: ...

    @abstractmethod
    def create_from_local_path(
        self, path: str | Path, job_id: Optional[str] = None
    ) -> Step1JobState: ...

    @abstractmethod
    def attach_doc(self, job_id: str, filename: str, content: str) -> Step1JobState: ...

    @abstractmethod
    def get_job(self, job_id: str) -> Optional[Step1JobState]: ...

    @abstractmethod
    def list_jobs(self, limit: int = 50) -> list[dict[str, Any]]: ...

    @abstractmethod
    def save_job(self, job: Step1JobState) -> None: ...

    @abstractmethod
    def delete_job(self, job_id: str) -> bool: ...

    @abstractmethod
    def source_dir(self, job_id: str) -> Path: ...

    @abstractmethod
    def docs_dir(self, job_id: str) -> Path: ...


def _validate_git_url(url: str) -> str:
    clean = url.strip()
    if not clean:
        raise ValueError("Repository URL cannot be empty.")
    allowed_prefixes = ("https://", "http://", "git@", "file://")
    if not clean.startswith(allowed_prefixes):
        raise ValueError(f"Unsupported Git URL scheme: `{clean}`")
    if any(ch in clean for ch in (";", "&", "|", "`", "$", "\n", "\r")):
        raise ValueError("Invalid characters in repository URL.")
    return clean


def _safe_filename(name: str, default: str = "snippet.f90") -> str:
    base = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(name).name)
    return base or default


def _handle_remove_readonly(func: Any, path: str, exc: Any) -> None:
    """Clear read-only bits (e.g., Windows `.git/objects/pack` files) and retry removal."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _rmtree_force(path: str | Path) -> None:
    target = Path(path)
    if not target.exists():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=_handle_remove_readonly)
    else:
        shutil.rmtree(target, onerror=_handle_remove_readonly)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class LocalJobStorage(SourceStorage):
    """Managed per-job dump at `<storage_root>/jobs/<job_id>/` backed by SQLite catalog."""

    def __init__(self, storage_root: str | Path = DEFAULT_STORAGE_ROOT) -> None:
        self.root = Path(storage_root).resolve()
        self.jobs_dir = self.root / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "jobs.db"
        self._lock = threading.Lock()
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS step1_jobs (
                    job_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    origin_kind TEXT NOT NULL,
                    origin_location TEXT NOT NULL,
                    storage_path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    state_json TEXT NOT NULL
                )
                """
            )

    def _alloc_job(self, origin: SourceOrigin, job_id: Optional[str] = None) -> tuple[Step1JobState, Path]:
        jid = job_id or f"job-{uuid.uuid4().hex[:10]}"
        job_dir = (self.jobs_dir / jid).resolve()
        (job_dir / "source").mkdir(parents=True, exist_ok=True)
        (job_dir / "docs").mkdir(parents=True, exist_ok=True)
        (job_dir / "artifacts").mkdir(parents=True, exist_ok=True)
        state = Step1JobState(
            job_id=jid,
            status="created",
            origin=origin,
            storage_path=str(job_dir),
        )
        return state, job_dir

    def source_dir(self, job_id: str) -> Path:
        return (self.jobs_dir / job_id / "source").resolve()

    def docs_dir(self, job_id: str) -> Path:
        return (self.jobs_dir / job_id / "docs").resolve()

    def artifacts_dir(self, job_id: str) -> Path:
        return (self.jobs_dir / job_id / "artifacts").resolve()

    def create_from_git_url(
        self, url: str, branch: Optional[str] = None, job_id: Optional[str] = None
    ) -> Step1JobState:
        clean_url = _validate_git_url(url)
        origin = SourceOrigin(kind="git_url", location=clean_url, branch=branch)
        state, job_dir = self._alloc_job(origin, job_id=job_id)
        src_target = job_dir / "source"

        cmd = ["git", "clone", "--depth", "1"]
        if branch:
            cmd.extend(["--branch", branch.strip()])
        cmd.extend([clean_url, str(src_target)])

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode != 0:
            _rmtree_force(job_dir)
            raise RuntimeError(f"git clone failed: {proc.stderr.strip() or proc.stdout.strip()}")

        # Remove .git metadata inside dump to keep storage slim
        git_meta = src_target / ".git"
        if git_meta.exists():
            _rmtree_force(git_meta)

        state.status = "stored"
        self.save_job(state)
        return state

    def create_from_snippet(
        self, filename: str, code: str, job_id: Optional[str] = None
    ) -> Step1JobState:
        safe_name = _safe_filename(filename, "snippet.f90")
        if not any(safe_name.lower().endswith(ext) for ext in (".f", ".f77", ".f90", ".f95", ".for", ".inc")):
            safe_name += ".f90"
        origin = SourceOrigin(kind="snippet", location=safe_name)
        state, job_dir = self._alloc_job(origin, job_id=job_id)
        (job_dir / "source" / safe_name).write_text(code, encoding="utf-8")
        state.status = "stored"
        self.save_job(state)
        return state

    def create_from_local_path(
        self, path: str | Path, job_id: Optional[str] = None
    ) -> Step1JobState:
        src = Path(path).resolve()
        if not src.exists():
            raise FileNotFoundError(f"Source path does not exist: {src}")
        origin = SourceOrigin(kind="local_path", location=str(src))
        state, job_dir = self._alloc_job(origin, job_id=job_id)
        dst_root = job_dir / "source"

        if src.is_file():
            shutil.copy2(src, dst_root / src.name)
        else:
            for item in src.rglob("*"):
                if any(part in _SKIP_COPY_DIRS for part in item.parts):
                    continue
                if item.is_file():
                    rel = item.relative_to(src)
                    dest = dst_root / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, dest)

        state.status = "stored"
        self.save_job(state)
        return state

    def attach_doc(self, job_id: str, filename: str, content: str) -> Step1JobState:
        job = self.get_job(job_id)
        if job is None:
            raise KeyError(f"Unknown job_id: {job_id}")
        safe_name = _safe_filename(filename, "notes.md")
        doc_path = self.docs_dir(job_id) / safe_name
        doc_path.write_text(content, encoding="utf-8")
        if safe_name not in job.attached_docs:
            job.attached_docs.append(safe_name)
        self.save_job(job)
        return job

    def list_stored_files(self, job_id: str) -> list[dict[str, Any]]:
        src = self.source_dir(job_id)
        if not src.exists():
            return []
        out: list[dict[str, Any]] = []
        for p in sorted(src.rglob("*")):
            if p.is_file():
                out.append(
                    {
                        "rel_path": str(p.relative_to(src)).replace("\\", "/"),
                        "size_bytes": p.stat().st_size,
                    }
                )
        return out

    def read_source_file(self, job_id: str, rel_path: str) -> str:
        src_root = self.source_dir(job_id)
        target = (src_root / rel_path).resolve()
        if not str(target).startswith(str(src_root)) or not target.is_file():
            raise FileNotFoundError(f"File not found inside job storage: {rel_path}")
        return target.read_text(encoding="utf-8", errors="replace")

    def save_job(self, job: Step1JobState) -> None:
        job.updated_at = utc_now_iso()
        payload = job.model_dump_json()
        # Also write manifest snapshot inside the job folder for inspection
        job_dir = Path(job.storage_path)
        if job_dir.exists():
            (job_dir / "artifacts" / "job_manifest.json").write_text(
                json.dumps(json.loads(payload), indent=2), encoding="utf-8"
            )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO step1_jobs (
                    job_id, status, origin_kind, origin_location,
                    storage_path, created_at, updated_at, state_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = excluded.status,
                    updated_at = excluded.updated_at,
                    state_json = excluded.state_json
                """,
                (
                    job.job_id,
                    job.status,
                    job.origin.kind,
                    job.origin.location,
                    job.storage_path,
                    job.created_at,
                    job.updated_at,
                    payload,
                ),
            )

    def get_job(self, job_id: str) -> Optional[Step1JobState]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT state_json FROM step1_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
        if row is None:
            return None
        return Step1JobState.model_validate_json(row["state_json"])

    def list_jobs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT job_id, status, origin_kind, origin_location,
                       storage_path, created_at, updated_at
                FROM step1_jobs
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_job(self, job_id: str) -> bool:
        job = self.get_job(job_id)
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM step1_jobs WHERE job_id = ?", (job_id,))
            deleted = cur.rowcount > 0
        if job and Path(job.storage_path).exists():
            _rmtree_force(job.storage_path)
        return deleted
