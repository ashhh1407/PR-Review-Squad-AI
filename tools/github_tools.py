"""GitHub REST API utilities for fetching PR diffs/metadata and posting review comments."""

from __future__ import annotations

import re
from typing import Any

import requests

PR_URL_PATTERN = re.compile(
    r"^https?://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/pull/(?P<pull_number>\d+)(?:/.*)?$"
)


def parse_pr_url(pr_url: str) -> tuple[str, str, int]:
    """Parse a GitHub Pull Request URL into (owner, repo, pull_number)."""
    match = PR_URL_PATTERN.match(pr_url.strip())
    if not match:
        raise ValueError(
            "Invalid GitHub PR URL. Expected format: https://github.com/<owner>/<repo>/pull/<number>"
        )
    return match.group("owner"), match.group("repo"), int(match.group("pull_number"))


def _build_headers(github_token: str | None = None, accept: str = "application/vnd.github+json") -> dict[str, str]:
    headers = {
        "Accept": accept,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "PR-Review-Squad-AI",
    }
    if github_token and github_token.strip():
        headers["Authorization"] = f"Bearer {github_token.strip()}"
    return headers


def fetch_github_pr(pr_url: str, github_token: str | None = None) -> dict[str, Any]:
    """Fetch PR metadata, changed filenames, and unified diff from the GitHub REST API."""
    owner, repo, pull_number = parse_pr_url(pr_url)
    base_url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pull_number}"

    meta_resp = requests.get(base_url, headers=_build_headers(github_token), timeout=20)
    if meta_resp.status_code != 200:
        raise RuntimeError(
            f"GitHub API error ({meta_resp.status_code}) fetching PR metadata: {meta_resp.text[:300]}"
        )
    meta = meta_resp.json()

    diff_resp = requests.get(
        base_url,
        headers=_build_headers(github_token, accept="application/vnd.github.v3.diff"),
        timeout=20,
    )
    if diff_resp.status_code != 200:
        raise RuntimeError(
            f"GitHub API error ({diff_resp.status_code}) fetching PR diff: {diff_resp.text[:300]}"
        )

    files_resp = requests.get(
        f"{base_url}/files",
        headers=_build_headers(github_token),
        params={"per_page": 100},
        timeout=20,
    )
    changed_files: list[str] = []
    if files_resp.status_code == 200:
        changed_files = [item.get("filename", "") for item in files_resp.json() if item.get("filename")]

    return {
        "owner": owner,
        "repo": repo,
        "pull_number": pull_number,
        "title": meta.get("title", "Untitled PR"),
        "author": meta.get("user", {}).get("login", "unknown"),
        "state": meta.get("state", "unknown"),
        "base_branch": meta.get("base", {}).get("ref", ""),
        "head_branch": meta.get("head", {}).get("ref", ""),
        "changed_files": changed_files,
        "diff": diff_resp.text,
    }


def post_pr_comment(pr_url: str, body: str, github_token: str) -> dict[str, Any]:
    """Post a Markdown review comment to the given GitHub Pull Request."""
    if not github_token or not github_token.strip():
        raise ValueError("A GitHub Personal Access Token (GITHUB_TOKEN) is required to post PR comments.")

    owner, repo, pull_number = parse_pr_url(pr_url)
    comments_url = f"https://api.github.com/repos/{owner}/{repo}/issues/{pull_number}/comments"
    resp = requests.post(
        comments_url,
        headers=_build_headers(github_token),
        json={"body": body},
        timeout=20,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"GitHub API error ({resp.status_code}) posting comment: {resp.text[:300]}"
        )
    data = resp.json()
    return {
        "id": data.get("id"),
        "html_url": data.get("html_url", ""),
    }
