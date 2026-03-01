"""
Repo handler — clone/open a Git repo, scan files, apply fixes, commit to a new branch.
"""
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

import git  # gitpython

SCANNABLE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx",
    ".cs", ".java", ".go", ".rs", ".cpp", ".h",
    ".yaml", ".yml", ".json", ".md", ".tf",
    ".sh", ".ps1", ".bicep",
}

EXCLUDE_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", "bin", "obj", ".next", ".nuxt",
    "coverage", ".pytest_cache", ".mypy_cache",
}


def clone_or_open(repo_url_or_path: str) -> tuple[git.Repo, str, bool]:
    """
    Clone a remote repo to a temp dir, or open a local path.
    Returns (Repo, repo_path, is_temp).
    is_temp=True means caller must call cleanup_temp() when done.
    """
    # Detect local path
    p = Path(repo_url_or_path)
    if p.exists() and p.is_dir():
        repo = git.Repo(str(p))
        return repo, str(p), False

    # Clone remote
    tmp_dir = tempfile.mkdtemp(prefix="tsgfixer_")
    try:
        repo = git.Repo.clone_from(repo_url_or_path, tmp_dir, depth=1)
        return repo, tmp_dir, True
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


def get_scannable_files(
    repo_path: str,
    extensions: Optional[set[str]] = None,
    exclude_dirs: Optional[set[str]] = None,
    max_files: int = 50,
) -> list[str]:
    """
    Walk the repo and return relative file paths that should be scanned.
    Prioritizes recently-modified files. Returns at most max_files paths.
    """
    exts = extensions or SCANNABLE_EXTENSIONS
    excl = exclude_dirs or EXCLUDE_DIRS
    root = Path(repo_path)

    candidates: list[tuple[float, str]] = []  # (mtime, rel_path)

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune excluded dirs in-place
        dirnames[:] = [
            d for d in dirnames
            if d not in excl and not d.startswith(".")
        ]

        for fname in filenames:
            fpath = Path(dirpath) / fname
            if fpath.suffix.lower() in exts:
                try:
                    mtime = fpath.stat().st_mtime
                    rel = str(fpath.relative_to(root)).replace("\\", "/")
                    candidates.append((mtime, rel))
                except OSError:
                    pass

    # Sort by most-recently-modified first
    candidates.sort(key=lambda x: x[0], reverse=True)
    return [rel for _, rel in candidates[:max_files]]


def read_file_safe(file_path: str, max_bytes: int = 100_000) -> Optional[str]:
    """Read a file, returning None if it can't be read or is too large (binary)."""
    try:
        size = Path(file_path).stat().st_size
        if size == 0:
            return ""
        if size > max_bytes:
            # Read only the first max_bytes to avoid huge context windows
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read(max_bytes)
            return content + f"\n... [truncated — file is {size} bytes] ..."

        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        # Heuristic: if more than 30% non-printable chars, treat as binary
        non_printable = sum(1 for c in content[:1000] if not c.isprintable() and c not in "\n\r\t")
        if len(content) > 0 and non_printable / min(len(content), 1000) > 0.3:
            return None
        return content
    except Exception:
        return None


def apply_fix(file_path: str, new_content: str) -> bool:
    """Write fixed content to file, creating a .tsgfixer.bak backup first."""
    try:
        p = Path(file_path)
        backup = p.with_suffix(p.suffix + ".tsgfixer.bak")
        # Write backup
        shutil.copy2(str(p), str(backup))
        # Write fix
        p.write_text(new_content, encoding="utf-8")
        return True
    except Exception:
        return False


def create_branch_and_commit(
    repo: git.Repo,
    changed_files: list[str],  # relative paths from repo root
    commit_message: str,
    branch_prefix: str = "tsgfixer/fixes",
    git_user_name: str = "",
    git_user_email: str = "",
) -> str:
    """
    Create a new branch, stage changed files, and commit.
    Returns the branch name.
    """
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    branch_name = f"{branch_prefix}-{timestamp}"

    # Set git identity if provided
    with repo.config_writer() as cw:
        if git_user_name:
            cw.set_value("user", "name", git_user_name)
        if git_user_email:
            cw.set_value("user", "email", git_user_email)

    # Create and checkout new branch
    new_branch = repo.create_head(branch_name)
    new_branch.checkout()

    # Stage changed files
    repo.index.add(changed_files)

    # Commit
    repo.index.commit(commit_message)

    return branch_name


def cleanup_temp(repo_path: str):
    """Remove a temporary cloned repo directory."""
    if repo_path and Path(repo_path).exists():
        shutil.rmtree(repo_path, ignore_errors=True)
