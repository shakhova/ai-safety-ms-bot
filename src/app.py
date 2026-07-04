"""
AI Teacher : Ms Bot — FastAPI web app
=====================================

Serves the gamified front-end and exposes the agent endpoints. Wires together:
  - the multi-agent ADK pipeline (GuardianTutor + ScenarioBot) in main_agents
  - the MCP server (scenarios + gamification) via an stdio client
Both have graceful fallbacks so the app always runs.
"""

import os
import json
import logging
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

# Load .env (GOOGLE_API_KEY etc.) before importing the agent layer.
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

from src.main_agents import (
    evaluate_response,
    generate_bot_followup,
    generate_scenario,
    is_llm_available,
    preflight_llm,
)
from src.mcp_client import MCPGameClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai_sandbox.app")

STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")
DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "mock_scenarios.json")

mcp_client = MCPGameClient()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await preflight_llm()
    await mcp_client.connect()
    logger.info(
        "AI Teacher : Ms Bot ready — LLM agent: %s | MCP server: %s",
        "live" if is_llm_available() else "fallback (no/exhausted key)",
        "connected" if mcp_client.connected else "fallback (local JSON)",
    )
    yield
    await mcp_client.close()


app = FastAPI(title="AI Teacher : Ms Bot", lifespan=lifespan)

if not os.path.exists(STATIC_DIR):
    os.makedirs(STATIC_DIR)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatMessage(BaseModel):
    message: str
    scenario_id: str
    turn: int = 0
    mode: str = "earning"  # "learning" (practice, no points) | "earning" (scored game)
    # Full scenario object — sent by the client for generated/bonus scenarios
    # that aren't part of the built-in set the server loads by id.
    scenario: dict | None = None


def _load_scenarios_local():
    with open(DATA_PATH, "r") as f:
        return json.load(f)["scenarios"]


async def _get_scenarios():
    """Prefer the MCP server; fall back to the local JSON file."""
    via_mcp = await mcp_client.get_all_scenarios()
    if via_mcp:
        return via_mcp, "mcp"
    return _load_scenarios_local(), "local"


BADGE_BY_FOCUS = {
    "data_privacy": "🛡️ Privacy Protector",
    "ai_literacy": "🕵️ Fact Checker",
    "data_protection": "🔒 Safe Sharer",
}


@app.get("/", response_class=HTMLResponse)
async def read_index():
    with open(os.path.join(STATIC_DIR, "index.html"), "r") as f:
        return f.read()


@app.get("/api/status")
async def status():
    """Surfaced in the UI so the demo can show which engines are live."""
    return {
        "llm_agent": "live" if is_llm_available() else "fallback",
        "mcp_server": "connected" if mcp_client.connected else "fallback",
    }


@app.get("/api/scenarios")
async def get_scenarios():
    scenarios, _ = await _get_scenarios()
    return scenarios


class GenerateRequest(BaseModel):
    avoid_ids: list[str] = []


@app.post("/api/generate_scenario")
async def generate(req: GenerateRequest):
    """Generate a brand-new scenario (LLM when a key is available, otherwise a
    curated bonus scenario)."""
    return await generate_scenario(req.avoid_ids)


@app.post("/api/chat")
async def chat(msg: ChatMessage):
    scenarios, _ = await _get_scenarios()
    scenario = next((s for s in scenarios if s["id"] == msg.scenario_id), None)
    if not scenario:
        # Generated / bonus scenario — use the object the client supplied.
        scenario = msg.scenario
    if not scenario:
        return JSONResponse(status_code=404, content={"error": "Scenario not found"})

    learning = msg.mode == "learning"

    # 1. Ms Bot evaluates the child's reply (LLM agent or fallback).
    verdict = await evaluate_response(msg.message, scenario, msg.mode)

    # 2. Gamification (Earning mode only) flows through the MCP server.
    badge_awarded = None
    bot_reply = None
    if not learning:
        if verdict["safe"]:
            focus = scenario.get("lesson_focus")
            badge_awarded = BADGE_BY_FOCUS.get(focus, "🌟 Safety Star")
            await mcp_client.award_points(verdict["points"], f"safe choice in {scenario['id']}")
            if badge_awarded:
                await mcp_client.grant_badge(badge_awarded)

        # 3. ScenarioBot (tricky persona) pushes back so the game continues.
        #    In Learning mode we stay calm and don't pressure the child.
        bot_reply = await generate_bot_followup(
            scenario, msg.message, verdict["safe"], msg.turn
        )

    return {
        "feedback": verdict["feedback"],
        "safe": verdict["safe"],
        "points_awarded": verdict["points"],
        "badge_awarded": badge_awarded,
        "bot_reply": bot_reply,
        "bot_persona": scenario.get("bot_persona"),
        "engine": verdict.get("engine"),
        "mode": msg.mode,
    }
