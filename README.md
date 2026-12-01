# PR-Review-Squad-AI

A 5-Agent Autonomous GitHub Pull Request Review & DevSecOps System powered by **Python**, **CrewAI**, **OpenRouter LLMs**, **Ruff**, **Bandit**, **SQLite**, and **Streamlit**.

## Architecture

```mermaid
flowchart TD
    UI[Streamlit Web App - app.py] --> Input{3 Input Modes}
    Input -->|GitHub PR URL| GH[tools/github_tools.py]
    Input -->|Local Repo Path| LG[tools/local_git_tool.py]
    Input -->|Direct Code / Diff| Code[Unified Diff / Python Snippet]

    GH --> Crew[agents/crew_pipeline.py - CrewAI]
    LG --> Crew
    Code --> Crew

    subgraph "5-Agent Crew (OpenRouter API)"
        A1[1. Architecture & Logic Analyst]
        A2[2. DevSecOps Security Auditor]
        A3[3. Code Quality & Linter Specialist]
        A4[4. QA Test Engineer]
        A5[5. Lead Repository Maintainer]
    end

    Crew --> A1 & A2 & A3
    A2 -->|AST + Regex| SA1[Bandit + Secret Scanner]
    A3 -->|Linting| SA2[Ruff Linter]
    A1 & A2 & A3 --> A4
    A1 & A2 & A3 & A4 --> A5

    A5 --> DB[(database/audit_db.py - SQLite)]
    A5 --> Tabs[6 Output Tabs + Downloads + Post to GitHub PR]
```

## Key Features

- **5 Specialized Autonomous Agents**:
  1. **Architecture & Logic Analyst**: Audits control flow, edge cases, time/space complexity, and resource leaks.
  2. **DevSecOps Security Auditor**: Combines deterministic `bandit` AST scanning and regex secret detection with OWASP Top 10 reasoning (`[CRITICAL]`, `[HIGH]`, `[MEDIUM]`, `[LOW]`).
  3. **Code Quality & Linter Specialist**: Runs `ruff` static analysis to enforce PEP8, type annotations, and maintainability.
  4. **QA Test Engineer**: Generates ready-to-run `pytest` unit tests targeting the exact bugs and edge cases found in the diff.
  5. **Lead Repository Maintainer**: Synthesizes all 4 reports into an executive review with an Approval Verdict (`APPROVE`, `REQUEST_CHANGES`, `BLOCK`), severity summary table, copy-pasteable patched code, and `pytest` suite.
- **3 Flexible Input Modes**:
  - Live GitHub Pull Request URL (via GitHub REST API, with optional 1-click comment posting back to the PR)
  - Local Git Repository Path (`git diff` via `subprocess`)
  - Direct Code/Diff Paste (pre-loaded with a realistic vulnerable Python sample for instant 1-click demo)
- **Persistent Audit History & Analytics**: SQLite (`audit_history.db`) tracks every review, verdict, and severity breakdown with Markdown & JSON report exports.

## Setup Guide

1. **Clone / Open the project directory**:
   ```bash
   cd ~/Desktop/PR-Review-Squad-AI
   ```
2. **Create and activate a virtual environment**:
   ```bash
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\Activate.ps1
   # macOS / Linux:
   source venv/bin/activate
   ```
3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
4. **Configure environment variables**:
   ```bash
   cp .env.example .env
   ```
   Add your `OPENROUTER_API_KEY` (and optional `OPENROUTER_MODEL` / `GITHUB_TOKEN`) directly in `.env`. You can also override keys in the Streamlit sidebar.
5. **Run the application**:
   ```bash
   streamlit run app.py
   ```

## Resume & Placement Talking Points

- **Multi-Agent Orchestration**: Designed a sequential 5-agent CrewAI pipeline where deterministic static analysis tools (`ruff`, `bandit`, regex secret scanning) ground LLM reasoning to eliminate hallucinated lint/security findings.
- **DevSecOps Automation**: Automated OWASP Top 10 auditing, secret-leak detection, and `pytest` regression generation with structured verdict gating (`APPROVE` / `REQUEST_CHANGES` / `BLOCK`).
- **End-to-End Engineering**: Built REST API integrations (GitHub PR diffs & comment posting), local `subprocess` Git tooling, SQLite audit analytics, and a real-time Streamlit dashboard.
