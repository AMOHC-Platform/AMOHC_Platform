"""Step 1 CLI: ingest legacy code into Storage, build Dependency Graph, and extract Knowledge."""

from __future__ import annotations

import argparse
import json
import sys

from f2jax.extractor import run_step1_pipeline
from f2jax.storage import DEFAULT_STORAGE_ROOT, LocalJobStorage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="f2jax",
        description="Step 1: Source Storage -> Dependency Graph -> Knowledge Extractor Agent",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Launch Step 1 App Web UI")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)

    p_ext = sub.add_parser("extract", help="Ingest a repo/URL/path into Storage and run Step 1 Extractor")
    p_ext.add_argument("location", help="Local path or GitLab/GitHub URL")
    p_ext.add_argument("--git", action="store_true", help="Treat location as a Git URL to shallow-clone")
    p_ext.add_argument("--branch", default=None)
    p_ext.add_argument("--storage", default=str(DEFAULT_STORAGE_ROOT))

    p_list = sub.add_parser("list-jobs", help="List jobs stored in SourceStorage")
    p_list.add_argument("--storage", default=str(DEFAULT_STORAGE_ROOT))

    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn
        from f2jax.web import create_app

        uvicorn.run(create_app(storage_root=args.storage if hasattr(args, "storage") else DEFAULT_STORAGE_ROOT), host=args.host, port=args.port)
        return 0

    if args.command == "list-jobs":
        st = LocalJobStorage(args.storage)
        for j in st.list_jobs():
            print(f"{j['job_id']}  [{j['status']}]  {j['origin_kind']}: {j['origin_location']}")
        return 0

    if args.command == "extract":
        st = LocalJobStorage(args.storage)
        if args.git or args.location.startswith(("https://", "http://", "git@")):
            job = st.create_from_git_url(args.location, branch=args.branch)
        else:
            job = st.create_from_local_path(args.location)
        done = run_step1_pipeline(st, job.job_id)
        assert done.knowledge is not None
        print(
            json.dumps(
                {
                    "job_id": done.job_id,
                    "status": done.status,
                    "storage_path": done.storage_path,
                    "executive_summary": done.knowledge.executive_summary,
                    "unit_card_count": len(done.knowledge.unit_cards),
                },
                indent=2,
            )
        )
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
