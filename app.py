"""Streamlit web application for PR-Review-Squad-AI."""

from __future__ import annotations

import importlib.util
import json
import os
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from agents.crew_pipeline import ReviewResult, run_pr_review_crew
from database.audit_db import get_all_reviews, get_analytics_summary, init_db, save_review
from tools.github_tools import fetch_github_pr, post_pr_comment
from tools.local_git_tool import get_local_git_diff

load_dotenv(override=True)
init_db()

DEMO_VULNERABLE_CODE = '''import os
import sqlite3
import subprocess

API_KEY = "AIzaSyD-DEMO-HARDCODED-SECRET-KEY-1234567890"

def get_user_orders(username, status_filter):
    conn = sqlite3.connect("orders.db")
    cursor = conn.cursor()
    # Vulnerable to SQL injection
    query = f"SELECT * FROM orders WHERE user = '{username}' AND status = '{status_filter}'"
    cursor.execute(query)
    rows = cursor.fetchall()
    return rows

def export_report(filename, data):
    try:
        f = open("/tmp/" + filename, "w")
        f.write(str(data))
    except:
        pass

def run_health_check(host):
    return subprocess.check_output("ping -c 1 " + host, shell=True)
'''

st.set_page_config(
    page_title="PR-Review-Squad-AI",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _tool_available(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def _render_sidebar() -> tuple[str, str, str]:
    with st.sidebar:
        st.title("🛡️ PR-Review-Squad-AI")
        st.caption("5-Agent Autonomous PR & DevSecOps System")
        st.divider()

        openrouter_key = st.text_input(
            "OPENROUTER_API_KEY",
            value=os.getenv("OPENROUTER_API_KEY", ""),
            type="password",
            help="Loaded from .env automatically, or override here.",
        )
        openrouter_model = st.text_input(
            "OpenRouter Model",
            value=os.getenv("OPENROUTER_MODEL", "openrouter/openai/gpt-4o-mini"),
            help="Any OpenRouter model ID (e.g. openrouter/openai/gpt-4o-mini, openrouter/google/gemini-2.5-flash).",
        )
        github_token = st.text_input(
            "GITHUB_TOKEN (Optional)",
            value=os.getenv("GITHUB_TOKEN", ""),
            type="password",
            help="Required for private repos or posting comments back to GitHub PRs.",
        )

        st.divider()
        st.subheader("System Status")
        ruff_ok = _tool_available("ruff")
        bandit_ok = _tool_available("bandit")
        summary = get_analytics_summary()

        st.markdown("- **Provider**: `OpenRouter`")
        st.markdown(f"- **Model**: `{openrouter_model}`")
        st.markdown(f"- **Ruff Linter**: {'🟢 Ready' if ruff_ok else '🔴 Missing'}")
        st.markdown(f"- **Bandit AST**: {'🟢 Ready' if bandit_ok else '🔴 Missing'}")
        st.markdown(f"- **SQLite Audits**: `{summary.get('total_reviews', 0)}` stored")

    return openrouter_key, openrouter_model, github_token


def _verdict_badge(verdict: str) -> str:
    if verdict == "APPROVE":
        return "🟢 **APPROVE**"
    if verdict == "BLOCK":
        return "🔴 **BLOCK**"
    return "🟡 **REQUEST_CHANGES**"


def main() -> None:
    openrouter_key, openrouter_model, github_token = _render_sidebar()

    st.title("Autonomous GitHub PR Review & DevSecOps Squad")
    st.markdown(
        "Multi-agent review pipeline combining **OpenRouter LLMs**, **Bandit**, **Ruff**, "
        "**Regex Secret Scanning**, and **Pytest Generation**."
    )

    input_mode = st.radio(
        "Select Input Source",
        options=[
            "Direct Code / Diff Paste",
            "Live GitHub PR URL",
            "Local Git Repo Path",
        ],
        horizontal=True,
    )

    code_or_diff = ""
    source_label = "Direct Snippet"
    context_metadata = ""
    active_pr_url = ""

    if input_mode == "Direct Code / Diff Paste":
        code_or_diff = st.text_area(
            "Paste Python Code or Unified Git Diff",
            value=DEMO_VULNERABLE_CODE,
            height=260,
        )
        source_label = "Direct Code / Diff Paste"

    elif input_mode == "Live GitHub PR URL":
        pr_url = st.text_input(
            "GitHub Pull Request URL",
            placeholder="https://github.com/owner/repo/pull/123",
        )
        if pr_url:
            active_pr_url = pr_url.strip()
            source_label = active_pr_url
            if st.button("Fetch PR Diff Preview"):
                try:
                    with st.spinner("Fetching PR metadata and diff from GitHub..."):
                        pr_data = fetch_github_pr(active_pr_url, github_token)
                    st.session_state["fetched_pr"] = pr_data
                    st.success(
                        f"Loaded PR #{pr_data['pull_number']}: {pr_data['title']} "
                        f"by @{pr_data['author']} ({len(pr_data['changed_files'])} files)"
                    )
                except Exception as exc:
                    st.error(f"Failed to fetch PR: {exc}")

        if "fetched_pr" in st.session_state:
            pr_data = st.session_state["fetched_pr"]
            with st.expander("Fetched PR Diff Preview", expanded=False):
                st.code(pr_data["diff"][:5000], language="diff")

    elif input_mode == "Local Git Repo Path":
        col1, col2 = st.columns([3, 1])
        with col1:
            repo_path = st.text_input("Local Git Repository Path", placeholder="C:\\path\\to\\repo")
        with col2:
            diff_target = st.text_input("Diff Target", value="HEAD")
        if repo_path:
            source_label = repo_path.strip()
            if st.button("Extract Local Git Diff"):
                try:
                    local_data = get_local_git_diff(repo_path, diff_target)
                    st.session_state["local_diff"] = local_data
                    if local_data["diff"]:
                        st.success("Extracted local git diff successfully.")
                    else:
                        st.warning("Working tree and HEAD diff are clean (empty diff).")
                except Exception as exc:
                    st.error(f"Failed to read local repo: {exc}")

        if "local_diff" in st.session_state and st.session_state["local_diff"].get("diff"):
            with st.expander("Local Git Diff Preview", expanded=False):
                st.code(st.session_state["local_diff"]["diff"][:5000], language="diff")

    run_clicked = st.button("🚀 Run 5-Agent PR Review Squad", type="primary", use_container_width=True)

    if run_clicked:
        if not openrouter_key.strip():
            st.error("Please paste your OPENROUTER_API_KEY in .env or in the sidebar.")
            st.stop()

        try:
            if input_mode == "Live GitHub PR URL":
                if not active_pr_url:
                    st.error("Please enter a GitHub PR URL.")
                    st.stop()
                pr_data = st.session_state.get("fetched_pr") or fetch_github_pr(active_pr_url, github_token)
                code_or_diff = pr_data["diff"]
                context_metadata = (
                    f"PR Title: {pr_data['title']}\n"
                    f"Author: {pr_data['author']}\n"
                    f"Branches: {pr_data['head_branch']} -> {pr_data['base_branch']}\n"
                    f"Changed Files: {', '.join(pr_data['changed_files'])}"
                )
            elif input_mode == "Local Git Repo Path":
                local_data = st.session_state.get("local_diff")
                if not local_data or not local_data.get("diff"):
                    st.error("Please extract a non-empty local git diff first.")
                    st.stop()
                code_or_diff = local_data["diff"]
                context_metadata = f"Local Repo: {local_data['repo_path']}\nGit Status:\n{local_data['status']}"

            progress_bar = st.progress(0, text="Initializing 5-Agent Crew...")
            status_box = st.status("Running 5-Agent PR Review Squad...", expanded=True)

            def _on_step(step_idx: int, agent_name: str) -> None:
                pct = int((step_idx / 5) * 100)
                progress_bar.progress(pct, text=f"Completed {step_idx}/5: {agent_name}")
                status_box.write(f"✅ **{agent_name}** completed.")

            result = run_pr_review_crew(
                code_or_diff=code_or_diff,
                openrouter_api_key=openrouter_key,
                context_metadata=context_metadata,
                model_name=openrouter_model,
                on_step_complete=_on_step,
            )
            status_box.update(label="5-Agent PR Review Complete!", state="complete", expanded=False)

            review_id = save_review(
                source_type=input_mode,
                source_label=source_label,
                verdict=result.verdict,
                counts=result.counts,
                full_report_md=result.final_review,
                report_payload=result.model_dump(),
            )
            st.session_state["last_result"] = result
            st.session_state["last_source_label"] = source_label
            st.session_state["last_pr_url"] = active_pr_url
            st.session_state["last_review_id"] = review_id

        except Exception as exc:
            st.error(f"Review execution failed: {exc}")

    st.divider()
    tabs = st.tabs(
        [
            "Final PR Review & Patch",
            "Logic & Complexity",
            "Security Audit (Bandit + AI)",
            "Code Quality (Ruff)",
            "Generated Pytest Suite",
            "Audit History & Analytics",
        ]
    )

    last_result: ReviewResult | None = st.session_state.get("last_result")

    with tabs[0]:
        if last_result:
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Verdict", last_result.verdict)
            c2.metric("Critical", last_result.counts.get("critical", 0))
            c3.metric("High", last_result.counts.get("high", 0))
            c4.metric("Medium", last_result.counts.get("medium", 0))
            c5.metric("Low", last_result.counts.get("low", 0))

            st.markdown(f"### Merge Decision: {_verdict_badge(last_result.verdict)}")
            st.markdown(last_result.final_review)

            pr_target = st.session_state.get("last_pr_url", "")
            if pr_target:
                if st.button("💬 Post Review to GitHub PR"):
                    try:
                        posted = post_pr_comment(pr_target, last_result.final_review, github_token)
                        st.success(f"Posted review comment: {posted.get('html_url')}")
                    except Exception as exc:
                        st.error(f"Could not post comment: {exc}")
        else:
            st.info("Run a review above to view the synthesized PR verdict and patched code.")

    with tabs[1]:
        if last_result:
            st.markdown(last_result.logic_report)
        else:
            st.info("Architecture & Logic Analyst output will appear here.")

    with tabs[2]:
        if last_result:
            st.markdown(last_result.security_report)
        else:
            st.info("DevSecOps Security Auditor (Bandit + Secret Scanner + OWASP) output will appear here.")

    with tabs[3]:
        if last_result:
            st.markdown(last_result.quality_report)
        else:
            st.info("Code Quality & Ruff Linter output will appear here.")

    with tabs[4]:
        if last_result:
            st.markdown(last_result.pytest_suite)
        else:
            st.info("QA Test Engineer's generated pytest suite will appear here.")

    with tabs[5]:
        summary: dict[str, Any] = get_analytics_summary()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Reviews", summary.get("total_reviews", 0))
        m2.metric("Approved", summary.get("approved_count", 0))
        m3.metric("Changes Requested", summary.get("changes_count", 0))
        m4.metric("Blocked", summary.get("blocked_count", 0))

        reviews = get_all_reviews()
        if reviews:
            st.subheader("Past Audit Reviews")
            for row in reviews:
                header = (
                    f"#{row['id']} | {row['timestamp']} | {row['verdict']} | "
                    f"{row['source_label']} (C:{row['critical_count']} H:{row['high_count']} "
                    f"M:{row['medium_count']} L:{row['low_count']})"
                )
                with st.expander(header):
                    dl1, dl2 = st.columns(2)
                    with dl1:
                        st.download_button(
                            "Download Markdown Report",
                            data=row["full_report_md"],
                            file_name=f"pr_review_{row['id']}.md",
                            mime="text/markdown",
                            key=f"md_{row['id']}",
                        )
                    with dl2:
                        st.download_button(
                            "Download JSON Report",
                            data=row["report_json"],
                            file_name=f"pr_review_{row['id']}.json",
                            mime="application/json",
                            key=f"json_{row['id']}",
                        )
                    st.markdown(row["full_report_md"])
        else:
            st.info("No audit reviews stored yet. Run your first review to populate analytics.")


if __name__ == "__main__":
    main()
