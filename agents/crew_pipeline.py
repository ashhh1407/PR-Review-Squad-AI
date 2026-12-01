"""5-Agent CrewAI pipeline for fast, concise PR review and DevSecOps auditing."""

from __future__ import annotations

import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from crewai import Agent, Crew, LLM, Process, Task
from pydantic import BaseModel, Field

from tools.static_analysis_tools import (
    run_bandit_analysis,
    run_ruff_analysis,
    scan_for_secrets,
)


class ReviewResult(BaseModel):
    """Structured output returned by the 5-agent PR review pipeline."""

    verdict: str = Field(default="REQUEST_CHANGES")
    counts: dict[str, int] = Field(
        default_factory=lambda: {"critical": 0, "high": 0, "medium": 0, "low": 0}
    )
    logic_report: str = ""
    security_report: str = ""
    quality_report: str = ""
    pytest_suite: str = ""
    final_review: str = ""


def _extract_verdict(text: str) -> str:
    """Parse the final verdict token from the Lead Maintainer output."""
    match = re.search(r"\b(BLOCK|REQUEST_CHANGES|APPROVE)\b", text)
    return match.group(1) if match else "REQUEST_CHANGES"


def _extract_severity_counts(security_text: str, final_text: str) -> dict[str, int]:
    """Count [CRITICAL], [HIGH], [MEDIUM], and [LOW] tags across audit outputs."""
    combined = f"{security_text}\n{final_text}".upper()
    return {
        "critical": len(re.findall(r"\[CRITICAL\]", combined)),
        "high": len(re.findall(r"\[HIGH\]", combined)),
        "medium": len(re.findall(r"\[MEDIUM\]", combined)),
        "low": len(re.findall(r"\[LOW\]", combined)),
    }


def _run_single_agent_task(agent: Agent, description: str, expected_output: str) -> str:
    """Execute a single-agent CrewAI task and return its raw string output."""
    task = Task(description=description, expected_output=expected_output, agent=agent)
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, verbose=False)
    crew.kickoff()
    return str(task.output.raw).strip() if task.output else ""


OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "openrouter/openai/gpt-4o-mini"


def _normalize_openrouter_model(model_name: str) -> str:
    """Ensure model identifier has the openrouter/ prefix for CrewAI."""
    cleaned = model_name.strip() or DEFAULT_OPENROUTER_MODEL
    if not cleaned.startswith("openrouter/"):
        cleaned = f"openrouter/{cleaned}"
    return cleaned


def run_pr_review_crew(
    code_or_diff: str,
    openrouter_api_key: str,
    context_metadata: str = "",
    model_name: str = DEFAULT_OPENROUTER_MODEL,
    on_step_complete: Callable[[int, str], None] | None = None,
) -> ReviewResult:
    """Execute the 5-agent PR review crew with parallel upstream analysis via OpenRouter."""
    if not openrouter_api_key or not openrouter_api_key.strip():
        raise ValueError("OPENROUTER_API_KEY is required. Paste it in .env or the sidebar.")
    if not code_or_diff or not code_or_diff.strip():
        raise ValueError("Code or diff input cannot be empty.")

    api_key = openrouter_api_key.strip()
    os.environ["OPENROUTER_API_KEY"] = api_key
    resolved_model = _normalize_openrouter_model(model_name)

    fast_llm = LLM(
        model=resolved_model,
        api_key=api_key,
        base_url=OPENROUTER_BASE_URL,
        temperature=0.1,
        max_tokens=450,
    )
    synth_llm = LLM(
        model=resolved_model,
        api_key=api_key,
        base_url=OPENROUTER_BASE_URL,
        temperature=0.1,
        max_tokens=850,
    )

    # Pre-run deterministic static analysis tools in parallel (< 0.5s) to avoid LLM tool-call round-trips
    with ThreadPoolExecutor(max_workers=3) as tool_pool:
        fut_bandit = tool_pool.submit(run_bandit_analysis.func, code_or_diff)
        fut_secrets = tool_pool.submit(scan_for_secrets.func, code_or_diff)
        fut_ruff = tool_pool.submit(run_ruff_analysis.func, code_or_diff)
        bandit_raw = fut_bandit.result()
        secrets_raw = fut_secrets.result()
        ruff_raw = fut_ruff.result()

    pr_context_block = f"PR Context:\n{context_metadata}\n\n" if context_metadata else ""
    target_payload = f"{pr_context_block}Code / Diff:\n```python\n{code_or_diff}\n```"

    architecture_analyst = Agent(
        role="Architecture & Logic Analyst",
        goal="Spot logic bugs, edge cases, complexity issues, and resource leaks concisely.",
        backstory="Principal Systems Architect. Gives crisp, high-signal bullet points with zero fluff.",
        llm=fast_llm,
        verbose=False,
        allow_delegation=False,
    )

    security_auditor = Agent(
        role="DevSecOps Security Auditor",
        goal="Classify security flaws and leaked secrets using Bandit, secret scan, and OWASP Top 10.",
        backstory="Staff AppSec Engineer. Outputs short tagged bullets ([CRITICAL], [HIGH], [MEDIUM], [LOW]).",
        llm=fast_llm,
        verbose=False,
        allow_delegation=False,
    )

    quality_specialist = Agent(
        role="Code Quality & Linter Specialist",
        goal="Summarize Ruff lint issues, missing type hints, and maintainability fixes briefly.",
        backstory="Python Maintainability Lead. Gives short, actionable bullets.",
        llm=fast_llm,
        verbose=False,
        allow_delegation=False,
    )

    qa_engineer = Agent(
        role="QA Test Engineer",
        goal="Write a compact, ready-to-run pytest suite for the key bugs and edge cases.",
        backstory="Senior SDET. Writes minimal, high-value pytest tests without verbose explanations.",
        llm=synth_llm,
        verbose=False,
        allow_delegation=False,
    )

    lead_maintainer = Agent(
        role="Lead Repository Maintainer",
        goal="Issue a concise executive PR verdict, severity table, and minimal patched code.",
        backstory="Lead Maintainer. Writes short, decisive merge reviews.",
        llm=synth_llm,
        verbose=False,
        allow_delegation=False,
    )

    step_lock = threading.Lock()
    completed_count = 0

    def _notify(agent_name: str) -> None:
        nonlocal completed_count
        with step_lock:
            completed_count += 1
            if on_step_complete:
                on_step_complete(completed_count, agent_name)

    # Stage 1: Run Agents 1, 2, and 3 in parallel
    stage1_jobs = {
        "Architecture & Logic Analyst": (
            architecture_analyst,
            (
                "Audit control flow, edge cases, time/space complexity, and resource leaks.\n"
                "STRICT LIMIT: Max 5 short bullet points (~120 words). No intro/outro, do NOT repeat input code.\n\n"
                f"{target_payload}"
            ),
            "5 concise bullet points covering logic bugs, complexity, and resource leaks.",
        ),
        "DevSecOps Security Auditor": (
            security_auditor,
            (
                "Review the deterministic Bandit and Secret Scanner outputs below + OWASP Top 10.\n"
                "Tag every issue with [CRITICAL], [HIGH], [MEDIUM], or [LOW].\n"
                "STRICT LIMIT: Max 6 short bullet points (~130 words). No intro/outro.\n\n"
                f"Bandit Output:\n{bandit_raw}\n\n"
                f"Secret Scanner Output:\n{secrets_raw}\n\n"
                f"{target_payload}"
            ),
            "Concise tagged security findings ([CRITICAL]/[HIGH]/[MEDIUM]/[LOW]).",
        ),
        "Code Quality & Linter Specialist": (
            quality_specialist,
            (
                "Summarize the deterministic Ruff output below, plus type-hint and PEP8 fixes.\n"
                "STRICT LIMIT: Max 5 short bullet points (~100 words). No intro/outro.\n\n"
                f"Ruff Output:\n{ruff_raw}\n\n"
                f"{target_payload}"
            ),
            "5 concise bullet points on Ruff findings and maintainability.",
        ),
    }

    stage1_results: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        future_to_name = {
            pool.submit(_run_single_agent_task, agent, desc, exp): name
            for name, (agent, desc, exp) in stage1_jobs.items()
        }
        for future in as_completed(future_to_name):
            name = future_to_name[future]
            stage1_results[name] = future.result()
            _notify(name)

    logic_out = stage1_results["Architecture & Logic Analyst"]
    security_out = stage1_results["DevSecOps Security Auditor"]
    quality_out = stage1_results["Code Quality & Linter Specialist"]

    # Stage 2: Run QA Test Engineer and Lead Repository Maintainer in parallel
    stage2_jobs = {
        "QA Test Engineer": (
            qa_engineer,
            (
                "Write 3-4 compact `pytest` unit tests covering the bugs and security fixes below.\n"
                "STRICT LIMIT: Output ONLY a single ```python code block with brief 1-line comments. No extra prose.\n\n"
                f"Logic Findings:\n{logic_out}\n\nSecurity Findings:\n{security_out}\n\n{target_payload}"
            ),
            "A compact, ready-to-run pytest ```python code block.",
        ),
        "Lead Repository Maintainer": (
            lead_maintainer,
            (
                "Synthesize the findings into a short executive PR review.\n"
                "STRICT LIMIT: Keep prose under 150 words. Include ONLY:\n"
                "1. **Verdict**: `APPROVE`, `REQUEST_CHANGES`, or `BLOCK` (use `BLOCK` if any [CRITICAL] exists)\n"
                "2. **Severity Table**: Markdown table for CRITICAL, HIGH, MEDIUM, LOW counts\n"
                "3. **Key Fixes**: Top 3-5 1-line action items\n"
                "4. **Patched Code**: Clean fixed Python code in a single ```python block\n\n"
                f"Logic:\n{logic_out}\n\nSecurity:\n{security_out}\n\nQuality:\n{quality_out}\n\n"
                f"{target_payload}"
            ),
            "Short executive PR review with Verdict, Severity Table, Key Fixes, and Patched Code.",
        ),
    }

    stage2_results: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        future_to_name = {
            pool.submit(_run_single_agent_task, agent, desc, exp): name
            for name, (agent, desc, exp) in stage2_jobs.items()
        }
        for future in as_completed(future_to_name):
            name = future_to_name[future]
            stage2_results[name] = future.result()
            _notify(name)

    qa_out = stage2_results["QA Test Engineer"]
    final_out = stage2_results["Lead Repository Maintainer"]

    verdict = _extract_verdict(final_out)
    counts = _extract_severity_counts(security_out, final_out)

    return ReviewResult(
        verdict=verdict,
        counts=counts,
        logic_report=logic_out,
        security_report=security_out,
        quality_report=quality_out,
        pytest_suite=qa_out,
        final_review=final_out,
    )
