"""Local Git repository diff extractor using subprocess."""

from __future__ import annotations

import subprocess
from pathlib import Path


def get_local_git_diff(repo_path: str, diff_target: str = "HEAD") -> dict[str, str]:
    """Extract unified git diff and changed files from a local repository path."""
    path = Path(repo_path.strip()).expanduser().resolve()
    if not path.exists() or not path.is_dir():
        raise ValueError(f"Repository path does not exist or is not a directory: {path}")

    check_git = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if check_git.returncode != 0 or check_git.stdout.strip().lower() != "true":
        raise ValueError(f"Directory is not a valid Git repository: {path}")

    diff_cmd = ["git", "-C", str(path), "diff", diff_target] if diff_target else ["git", "-C", str(path), "diff"]
    diff_proc = subprocess.run(
        diff_cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    if diff_proc.returncode != 0:
        raise RuntimeError(f"Failed to run git diff: {diff_proc.stderr.strip()}")

    diff_text = diff_proc.stdout.strip()
    if not diff_text:
        # Fallback to unstaged working-tree diff if HEAD diff is empty
        fallback_proc = subprocess.run(
            ["git", "-C", str(path), "diff"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        diff_text = fallback_proc.stdout.strip()

    status_proc = subprocess.run(
        ["git", "-C", str(path), "status", "--short"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
    )

    return {
        "repo_path": str(path),
        "status": status_proc.stdout.strip(),
        "diff": diff_text,
    }
