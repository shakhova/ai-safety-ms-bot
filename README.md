# AI Teacher : Ms Bot 👩‍🏫 — The Guardian Tutor for Kids 🛡️

## Overview
**AI Teacher : Ms Bot** is a gamified, safety-first **multi-agent system** that teaches children
(UK Key Stage 2, ages 7–11) about AI literacy, data privacy, and digital safety by letting
them *practise* spotting online tricks in a monitored, simulated playground.

## Problem
Children are increasingly exposed to AI tools and online strangers, but lack the critical
thinking to protect their data, spot deepfakes, or recognise manipulation. Telling kids the
rules doesn't work — they need a safe place to *make mistakes and learn from them*.

## Solution
Kids chat with a simulated "tricky" AI persona (e.g. a hacker offering free Robux). A
background **Guardian Tutor** agent watches every reply: it praises safe choices, gently
explains the risk when a child slips up, and awards points and badges — turning safety into a
game. A hard PII guardrail ensures a child can never actually leak personal data, even by
accident.

## Architecture & Course Concepts Demonstrated
```
Browser (static/) ──HTTP──> FastAPI (src/app.py)
                               │
            ┌──────────────────┼─────────────────────┐
            ▼                  ▼                     ▼
   ScenarioBot agent    GuardianTutor agent     MCP client
   (LLM persona,        (LLM, structured        (stdio) ──> sandbox_mcp_server.py
    multi-turn)          SafetyVerdict)                     (scenarios + points + badges)
                               │
                         SecurityLayer (PII guardrail, always-on)
```

| # | Concept | Where | What it does |
|---|---------|-------|--------------|
| 1 | **Multi-Agent System (ADK)** | `src/main_agents.py` | Two real `google.adk` `LlmAgent`s: `ScenarioBot` (role-plays the trickster, multi-turn) and `GuardianTutor` (evaluates safety, returns a structured Pydantic `SafetyVerdict`). |
| 2 | **MCP Server** | `src/sandbox_mcp_server.py` + `src/mcp_client.py` | A `FastMCP` server exposes `get_all_scenarios`, `award_points`, `grant_badge`, `get_user_state`. The web app connects to it as a **live MCP client over stdio** — scenarios and gamification genuinely flow through MCP. |
| 3 | **Security** | `src/security.py` | An always-on PII guardrail (email, phone, UK postcode, password/name/address disclosures) that blocks leaks *before* any reply is accepted. |
| 4 | **Agent Skills** | `src/skills/evaluate_safety/SKILL.md` | The skill definition is loaded at runtime and injected into the GuardianTutor's instruction — it literally drives the agent's evaluation behaviour. |
| 5 | **Deployability** | `Makefile`, `requirements.txt`, `.env` | One-command run; secrets via env vars (never hardcoded). |

### Graceful fallback (why this runs anywhere, for free)
Every LLM call is wrapped in a graceful fallback. A startup **preflight** probes the API once:
- **Valid key with quota** → the live ADK agents run (dynamic persona + LLM safety reasoning).
- **No key / exhausted credits / offline** → the system degrades to a transparent,
  deterministic rules engine (keyword + PII matching with scripted persona follow-ups).

This means the demo **always works**, even with no API budget, and the LLM path lights up
automatically the moment a working key is present. `GET /api/status` reports which engines are
live. This is the same "Kaggle-safe, runs without paid APIs" approach used by past winning
projects.

## Setup

1. **Install dependencies:**
   ```bash
   make install
   ```

2. **(Optional) Add a Gemini API key** to enable the live LLM agents. The app runs fine
   without one (deterministic fallback). For a **free** key with no billing required, create
   one at <https://aistudio.google.com/app/apikey> in a project **without** billing enabled,
   then copy `.env.example` to `.env` and paste your key:
   ```bash
   cp .env.example .env   # then edit GOOGLE_API_KEY
   ```
   ```
   GOOGLE_GENAI_USE_VERTEXAI=FALSE
   GOOGLE_API_KEY=AIza...your_key...
   ```
   > Note: a billing-attached key with depleted prepayment credits returns HTTP 429 and the
   > app will (correctly) fall back to deterministic mode.

3. **Run the web app:**
   ```bash
   make run
   ```
   Open <http://127.0.0.1:8080>.

4. **Run the multi-agent CLI demo:**
   ```bash
   make simulate
   ```

5. **Run the MCP server standalone** (the web app launches it automatically, but you can run
   it on its own to inspect the tools):
   ```bash
   make mcp-server
   ```

## Project layout
```
ai_sandbox_agent/
├── src/
│   ├── app.py                 # FastAPI app: wires agents + MCP, multi-turn chat
│   ├── main_agents.py         # ADK ScenarioBot + GuardianTutor (+ deterministic fallback)
│   ├── security.py            # PII guardrail
│   ├── sandbox_mcp_server.py  # FastMCP server (scenarios + gamification)
│   ├── mcp_client.py          # stdio MCP client used by the app
│   └── skills/evaluate_safety/SKILL.md
├── data/mock_scenarios.json   # the three safety scenarios
├── static/                    # index.html, styles.css, app.js, dinosaur.png
├── Makefile
└── requirements.txt
```

## Safety note
The "tricky" persona is heavily constrained to stay age-appropriate and never produce genuinely
harmful content or real instructions — it is a *simulation* for teaching. No personal data
entered by a child is ever stored or sent externally; the PII guardrail redacts and blocks it.
