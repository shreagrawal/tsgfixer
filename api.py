"""
FastAPI backend — all TSGFixer operations exposed as REST + SSE endpoints.
"""
import asyncio
import json
import time
import traceback
from typing import Any, AsyncGenerator, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import config as cfg_module
import auth as auth_module
import doc_fetcher
import llm_engine
import repo_handler

app = FastAPI(title="TSGFixer API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174", "http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Pydantic models ─────────────────────────────────────────────────────────

class ConfigIn(BaseModel):
    anthropic_api_key: str = ""
    azureauth_path: str = ""
    sharepoint_tenant: str = "microsoft.sharepoint.com"
    default_branch_prefix: str = "tsgfixer/fixes"
    git_user_name: str = ""
    git_user_email: str = ""
    max_files: int = 50
    engms_resource: str = "https://graph.microsoft.com"


class FetchDocsRequest(BaseModel):
    urls: list[str]


class ExtractGuidelinesRequest(BaseModel):
    doc_texts: dict[str, str]


class ScanRepoRequest(BaseModel):
    repo_url: str
    guidelines: dict


class ApplyFixesRequest(BaseModel):
    repo_path: str
    fixes: dict[str, str]  # file_path → new_content
    branch_prefix: str = "tsgfixer/fixes"


class RunRequest(BaseModel):
    repo_url: str
    doc_urls: list[str]


# ─── Config endpoints ────────────────────────────────────────────────────────

@app.get("/api/config")
def get_config():
    return cfg_module.load()


@app.post("/api/config")
def save_config(body: ConfigIn):
    cfg_module.save(body.model_dump())
    auth_module.clear_cache()
    return {"status": "ok"}


# ─── Fetch docs ──────────────────────────────────────────────────────────────

@app.post("/api/fetch-docs")
async def fetch_docs(body: FetchDocsRequest):
    if not body.urls:
        raise HTTPException(status_code=400, detail="At least one URL is required")
    cfg = cfg_module.load()
    texts = await asyncio.to_thread(doc_fetcher.fetch_multiple, body.urls, cfg)
    return {"doc_texts": texts}


# ─── Extract guidelines ──────────────────────────────────────────────────────

@app.post("/api/extract-guidelines")
async def extract_guidelines(body: ExtractGuidelinesRequest):
    cfg = cfg_module.load()
    try:
        api_key = llm_engine.get_api_key(cfg)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    result = await asyncio.to_thread(
        llm_engine.extract_guidelines, body.doc_texts, api_key
    )
    return result


# ─── Scan repo ───────────────────────────────────────────────────────────────

@app.post("/api/scan-repo")
async def scan_repo(body: ScanRepoRequest):
    cfg = cfg_module.load()
    try:
        api_key = llm_engine.get_api_key(cfg)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    def _scan():
        repo, repo_path, is_temp = repo_handler.clone_or_open(body.repo_url)
        try:
            files = repo_handler.get_scannable_files(
                repo_path,
                max_files=cfg.get("max_files", 50),
            )
            results = {}
            for rel_path in files:
                full_path = f"{repo_path}/{rel_path}"
                content = repo_handler.read_file_safe(full_path)
                if content is None:
                    continue
                scan_result = llm_engine.scan_file_for_violations(
                    rel_path, content, body.guidelines, api_key
                )
                if scan_result.get("violations"):
                    results[rel_path] = scan_result
            return {"scan_results": results, "repo_path": repo_path, "is_temp": is_temp}
        except Exception:
            if is_temp:
                repo_handler.cleanup_temp(repo_path)
            raise

    result = await asyncio.to_thread(_scan)
    return result


# ─── Apply fixes ─────────────────────────────────────────────────────────────

@app.post("/api/apply-fixes")
async def apply_fixes(body: ApplyFixesRequest):
    cfg = cfg_module.load()

    def _apply():
        repo = None
        try:
            repo_obj, repo_path, is_temp = repo_handler.clone_or_open(body.repo_path)
            repo = repo_obj
        except Exception:
            repo_path = body.repo_path
            is_temp = False
            import git
            repo = git.Repo(repo_path)

        changed = []
        for rel_path, new_content in body.fixes.items():
            full = f"{repo_path}/{rel_path}"
            if repo_handler.apply_fix(full, new_content):
                changed.append(rel_path)

        if not changed:
            return {"branch": None, "changed_files": []}

        branch = repo_handler.create_branch_and_commit(
            repo, changed,
            commit_message="fix: apply TSGFixer guideline corrections",
            branch_prefix=body.branch_prefix or cfg.get("default_branch_prefix", "tsgfixer/fixes"),
            git_user_name=cfg.get("git_user_name", ""),
            git_user_email=cfg.get("git_user_email", ""),
        )
        return {"branch": branch, "changed_files": changed}

    result = await asyncio.to_thread(_apply)
    return result


# ─── SSE helpers ─────────────────────────────────────────────────────────────

def _sse(event_type: str, message: str, data: Any = None) -> str:
    payload = {"type": event_type, "message": message, "data": data}
    return f"data: {json.dumps(payload)}\n\n"


# ─── All-in-one SSE run pipeline ─────────────────────────────────────────────

@app.post("/api/run/start")
async def run_start(body: RunRequest):
    """Create a job and return job_id for streaming."""
    import uuid
    job_id = str(uuid.uuid4())
    _jobs[job_id] = body
    return {"job_id": job_id}


_jobs: dict[str, RunRequest] = {}


@app.get("/api/run/stream/{job_id}")
async def run_stream(job_id: str):
    body = _jobs.pop(job_id, None)
    if body is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return StreamingResponse(
        _run_pipeline(body.repo_url, body.doc_urls),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


async def _run_pipeline(repo_url: str, doc_urls: list[str]) -> AsyncGenerator[str, None]:
    """
    All-in-one SSE pipeline:
      Phase 1 — Fetch docs
      Phase 2 — Extract guidelines
      Phase 3 — Clone repo + scan files
      Phase 4 — Apply fixes
      Phase 5 — Commit to new branch
    """
    cfg = cfg_module.load()
    repo_path: Optional[str] = None
    is_temp = False

    try:
        # ── Phase 1: Fetch docs ────────────────────────────────────────
        yield _sse("phase", "Phase 1/5 — Fetching guideline documents", {"phase": 1})

        for url in doc_urls:
            yield _sse("progress", f"Fetching: {url}")

        doc_texts: dict[str, str] = await asyncio.to_thread(
            doc_fetcher.fetch_multiple, doc_urls, cfg
        )

        for url, text in doc_texts.items():
            status = "ok" if not text.startswith("[Error") else "error"
            preview = text[:120].replace("\n", " ")
            yield _sse("progress", f"[{status}] {url}: {len(text)} chars — {preview}...")

        # ── Phase 2: Extract guidelines ────────────────────────────────
        yield _sse("phase", "Phase 2/5 — Extracting guidelines with Claude", {"phase": 2})

        try:
            api_key = llm_engine.get_api_key(cfg)
        except ValueError as e:
            yield _sse("error", str(e))
            return

        guidelines: dict = await asyncio.to_thread(
            llm_engine.extract_guidelines, doc_texts, api_key
        )

        rule_count = len(guidelines.get("guidelines", []))
        yield _sse("progress", f"Extracted {rule_count} guidelines")
        yield _sse("progress", f"Summary: {guidelines.get('summary', '')}")
        yield _sse("guidelines", "Guidelines extracted", guidelines)

        # ── Phase 3: Clone repo + scan files ──────────────────────────
        yield _sse("phase", "Phase 3/5 — Cloning repo and scanning files", {"phase": 3})
        yield _sse("progress", f"Cloning: {repo_url}")

        try:
            repo_obj, repo_path, is_temp = await asyncio.to_thread(
                repo_handler.clone_or_open, repo_url
            )
        except Exception as e:
            yield _sse("error", f"Failed to clone repo: {e}")
            return

        max_files = cfg.get("max_files", 50)
        files = await asyncio.to_thread(
            repo_handler.get_scannable_files, repo_path, None, None, max_files
        )

        yield _sse("progress", f"Found {len(files)} scannable files (limit: {max_files})")

        if len(files) == max_files:
            yield _sse("progress",
                       f"Warning: hit max_files limit ({max_files}). "
                       "Most-recently-modified files were prioritised. "
                       "Increase max_files in Settings to scan more.")

        scan_results: dict[str, dict] = {}

        for i, rel_path in enumerate(files, 1):
            yield _sse("file", f"[{i}/{len(files)}] Scanning: {rel_path}")
            full_path = f"{repo_path}/{rel_path}"
            content = await asyncio.to_thread(repo_handler.read_file_safe, full_path)
            if content is None:
                yield _sse("progress", f"  Skipped (binary or unreadable): {rel_path}")
                continue

            result = await asyncio.to_thread(
                llm_engine.scan_file_for_violations,
                rel_path, content, guidelines, api_key
            )

            violations = result.get("violations", [])
            if violations:
                yield _sse("progress", f"  {len(violations)} violation(s) found")
                scan_results[rel_path] = result
            else:
                yield _sse("progress", f"  Clean")

        total_violations = sum(
            len(v.get("violations", [])) for v in scan_results.values()
        )
        yield _sse("progress",
                   f"Scan complete: {len(scan_results)} files with violations, "
                   f"{total_violations} total violations")

        # ── Phase 4: Apply fixes ───────────────────────────────────────
        yield _sse("phase", "Phase 4/5 — Applying fixes", {"phase": 4})

        fixes: dict[str, str] = {}
        for rel_path, scan_result in scan_results.items():
            new_content = scan_result.get("fixed_content")
            if new_content:
                fixes[rel_path] = new_content

        if not fixes:
            yield _sse("progress", "No fixes to apply (violations found but no auto-fix generated)")
        else:
            for rel_path, new_content in fixes.items():
                full_path = f"{repo_path}/{rel_path}"
                ok = await asyncio.to_thread(repo_handler.apply_fix, full_path, new_content)
                status = "Fixed" if ok else "Failed to fix"
                yield _sse("progress", f"  {status}: {rel_path}")

        # ── Phase 5: Commit ────────────────────────────────────────────
        yield _sse("phase", "Phase 5/5 — Committing to new branch", {"phase": 5})

        branch_name = None
        if fixes:
            changed_files = list(fixes.keys())
            try:
                branch_name = await asyncio.to_thread(
                    repo_handler.create_branch_and_commit,
                    repo_obj, changed_files,
                    f"fix: apply TSGFixer corrections ({len(changed_files)} files)",
                    cfg.get("default_branch_prefix", "tsgfixer/fixes"),
                    cfg.get("git_user_name", ""),
                    cfg.get("git_user_email", ""),
                )
                yield _sse("progress", f"Committed to branch: {branch_name}")
            except Exception as e:
                yield _sse("progress", f"Warning: commit failed — {e}")
        else:
            yield _sse("progress", "No fixes applied, skipping commit")

        # ── Final result ───────────────────────────────────────────────
        run_result = {
            "guidelines": guidelines,
            "scan_results": scan_results,
            "fixed_files": list(fixes.keys()),
            "branch": branch_name,
            "repo_path": repo_path,
            "total_violations": total_violations,
            "files_scanned": len(files),
            "files_fixed": len(fixes),
        }
        yield _sse("result", "TSGFixer run complete", run_result)

    except Exception as e:
        tb = traceback.format_exc()
        yield _sse("error", f"Unexpected error: {e}\n{tb}")

    finally:
        if is_temp and repo_path:
            await asyncio.to_thread(repo_handler.cleanup_temp, repo_path)
