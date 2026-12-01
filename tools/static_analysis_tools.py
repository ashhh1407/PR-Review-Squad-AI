"""Deterministic static analysis tools (Ruff, Bandit, Regex Secret Scanner) for CrewAI agents."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from typing import Iterator

from crewai.tools import tool

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("AWS Access Key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("Stripe Secret Key", re.compile(r"\bsk_(?:live|test)_[0-9a-zA-Z]{24,}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9a-zA-Z-]{10,48}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    (
        "Hardcoded Secret Assignment",
        re.compile(
            r"""(?i)\b(?:api_key|apikey|secret_key|secret|password|passwd|access_token|auth_token)\b\s*=\s*['"][^'"]{8,}['"]"""
        ),
    ),
]


def _extract_python_code(code_or_diff: str) -> str:
    """Extract Python source from a unified diff (added/context lines) or return raw code as-is."""
    lines = code_or_diff.splitlines()
    is_diff = any(line.startswith(("diff --git ", "@@ ", "+++ ", "--- ")) for line in lines)
    if not is_diff:
        return code_or_diff

    extracted: list[str] = []
    for line in lines:
        if line.startswith(("diff --git ", "index ", "--- ", "+++ ", "@@ ")):
            continue
        if line.startswith("+"):
            extracted.append(line[1:])
        elif line.startswith(" "):
            extracted.append(line[1:])
    return "\n".join(extracted) if extracted else code_or_diff


@contextmanager
def _temp_python_file(code_or_diff: str) -> Iterator[str]:
    """Write extracted Python code to a temporary file and ensure cleanup."""
    source = _extract_python_code(code_or_diff)
    fd, temp_path = tempfile.mkstemp(suffix=".py", prefix="pr_squad_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(source)
        yield temp_path
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def _run_cli_tool(cmd: list[str], temp_path: str) -> str:
    """Execute a static analysis CLI tool and normalize its output."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except FileNotFoundError:
        return f"Tool executable not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return f"Tool timed out after 30s: {' '.join(cmd)}"

    output = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    combined = "\n".join(part for part in (output, err) if part)
    return combined.replace(temp_path, "target_code.py") if combined else "No issues reported."


@tool("Ruff Linter")
def run_ruff_analysis(code_or_diff: str) -> str:
    """Run Ruff static linter on the provided Python code or unified diff."""
    with _temp_python_file(code_or_diff) as temp_path:
        return _run_cli_tool(
            [sys.executable, "-m", "ruff", "check", "--select", "ALL", "--output-format", "concise", temp_path],
            temp_path,
        )


@tool("Bandit Security Scanner")
def run_bandit_analysis(code_or_diff: str) -> str:
    """Run Bandit AST security vulnerability scanner on the provided Python code or unified diff."""
    with _temp_python_file(code_or_diff) as temp_path:
        return _run_cli_tool(
            [sys.executable, "-m", "bandit", "-q", "-f", "txt", temp_path],
            temp_path,
        )


@tool("Regex Secret Scanner")
def scan_for_secrets(code_or_diff: str) -> str:
    """Scan code or diff for hardcoded API keys, tokens, passwords, and private keys."""
    findings: list[str] = []
    for line_no, line in enumerate(code_or_diff.splitlines(), start=1):
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                preview = line.strip()[:100]
                findings.append(f"[CRITICAL] Line {line_no} ({label}): {preview}")

    if not findings:
        return "No hardcoded secrets or API keys detected by regex scanner."
    return "\n".join(findings)
