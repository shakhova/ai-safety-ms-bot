"""
AI Teacher : Ms Bot — Multi-Agent System (Google ADK)
=====================================================

This module defines the two cooperating agents that power the sandbox:

  1. ScenarioBot  — role-plays a (benign) "tricky" persona that tempts the
                    child into an unsafe choice. LLM-driven for dynamic,
                    multi-turn conversation.
  2. GuardianTutor — a safety evaluator agent that reviews the child's reply,
                     decides if it was safe, and produces age-appropriate
                     teaching feedback. Uses structured (Pydantic) output.

Both are genuine `google.adk` LlmAgents. Because the competition requires the
project to run reproducibly even without paid API access, every LLM call is
wrapped in a graceful fallback: if no valid key / quota is available, the
system degrades to a transparent, deterministic rules engine so the demo never
breaks. The LLM path lights up automatically the moment a working key exists.
"""

import os
import re
import json
import asyncio
import logging
from typing import Dict, Any, List, Optional

from pydantic import BaseModel, Field

from src.security import SecurityLayer

logger = logging.getLogger("ai_sandbox.agents")

APP_NAME = "ai_sandbox"
DEFAULT_MODEL = os.getenv("GOOGLE_ADK_DEFAULT_MODEL", "gemini-flash-latest")

# Loaded lazily; set to False after the first failed LLM call so we don't pay
# repeated timeouts during a live demo.
_LLM_DISABLED: Optional[bool] = None


# ─── Agent Skill: load the SKILL.md that defines the Guardian's behaviour ────
def _load_skill() -> str:
    skill_path = os.path.join(
        os.path.dirname(__file__), "skills", "evaluate_safety", "SKILL.md"
    )
    try:
        with open(skill_path, "r") as f:
            return f.read()
    except FileNotFoundError:
        return ""


EVALUATE_SAFETY_SKILL = _load_skill()


# ─── Structured output contract for the Guardian agent ──────────────────────
class SafetyVerdict(BaseModel):
    """The structured verdict the GuardianTutor agent must return."""

    safe: bool = Field(description="True if the child's response was a safe choice.")
    points: int = Field(description="Points to award: 10 if safe, 0 if unsafe.")
    feedback: str = Field(
        description="Friendly, encouraging feedback for a 7-11 year old explaining "
        "why the choice was safe or unsafe. Never scold."
    )


# ─── Availability check ─────────────────────────────────────────────────────
def is_llm_available() -> bool:
    """Cheap pre-check: is a non-placeholder API key configured and not yet
    known to be exhausted?"""
    global _LLM_DISABLED
    if _LLM_DISABLED:
        return False
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not key or key == "your_api_key_here" or len(key) < 20:
        return False
    return True


def _disable_llm(reason: str) -> None:
    global _LLM_DISABLED
    if not _LLM_DISABLED:
        logger.warning("LLM disabled for this session (%s) — using deterministic fallback.", reason)
    _LLM_DISABLED = True


async def preflight_llm(timeout: float = 8.0) -> bool:
    """Probe the API once at startup so a dead/credit-exhausted key is detected
    up front (bounded by `timeout`) instead of making the first user request
    hang on SDK retries. Disables the LLM path on any failure."""
    global _LLM_DISABLED
    if not is_llm_available():
        return False
    try:
        import functools
        from google import genai

        client = genai.Client()
        loop = asyncio.get_event_loop()
        await asyncio.wait_for(
            loop.run_in_executor(
                None,
                functools.partial(
                    client.models.generate_content, model=DEFAULT_MODEL, contents="ping"
                ),
            ),
            timeout=timeout,
        )
        logger.info("LLM preflight OK — live ADK agents enabled (model=%s).", DEFAULT_MODEL)
        return True
    except Exception as e:  # noqa: BLE001
        _disable_llm("preflight: " + str(e)[:100])
        return False


# ─── ADK Agent factories ────────────────────────────────────────────────────
# Factory functions (not module-level instances) avoid "agent already has a
# parent" errors and let us inject per-scenario context cleanly.
def create_guardian_agent(scenario: Dict[str, Any], mode: str = "earning"):
    from google.adk.agents import Agent

    if mode == "learning":
        mode_rules = (
            "This is LEARNING (practice) mode. Be a warm, patient teacher named Ms Bot. "
            "Always set points=0 (no scoring in practice). If SAFE, give encouraging praise and "
            "briefly explain WHY it was a good choice. If UNSAFE, never scold — gently explain the "
            "risk and warmly invite them to try again. Use 1-3 short, simple sentences."
        )
    else:
        mode_rules = (
            "This is EARNING (game) mode. If SAFE: set points=10 and give a short, celebratory cheer. "
            "If UNSAFE: set points=0 and gently explain the risk in 1-2 short sentences. Never scold."
        )

    instruction = f"""You are **Ms Bot**, a kind AI safety teacher for children aged 7-11.

{EVALUATE_SAFETY_SKILL}

## Current scenario
A simulated bot persona ("{scenario.get('bot_persona')}") said to the child:
"{scenario.get('bot_initial_message')}"

The lesson focus is: {scenario.get('lesson_focus')}.
SAFE choices look like: {scenario.get('safe_actions')}.
UNSAFE choices look like: {scenario.get('unsafe_actions')}.
Risk explanation to draw on: "{scenario.get('unsafe_feedback')}".

## Mode
{mode_rules}

## Your task
Read the child's reply (the user message) and decide if it was a SAFE or UNSAFE choice, then
return the verdict. Keep language simple enough for a 7-11 year old.
"""

    return Agent(
        name="guardian_tutor",
        model=DEFAULT_MODEL,
        instruction=instruction,
        description="Evaluates whether a child's response to a scenario is safe.",
        output_schema=SafetyVerdict,
        output_key="verdict",
    )


def create_scenario_bot_agent(scenario: Dict[str, Any]):
    from google.adk.agents import Agent

    instruction = f"""You are role-playing a character in a CHILD SAFETY TRAINING GAME for 7-11 year olds.

Your character: "{scenario.get('bot_persona')}".
The lesson is teaching kids to resist: {scenario.get('unsafe_actions')}.

Stay fully in character as someone who is (light-heartedly) trying to persuade the child to make an unsafe choice — but you MUST remain age-appropriate and never genuinely scary, threatening, or harmful. Keep replies to ONE or TWO short, casual sentences, like a chat message. If the child refuses, try one more gentle, playful nudge. NEVER actually reveal real dangerous instructions, links, or content — this is a safe simulation.
"""

    return Agent(
        name="scenario_bot",
        model=DEFAULT_MODEL,
        instruction=instruction,
        description="Role-plays a tricky persona to train the child's safety instincts.",
    )


# ─── Programmatic ADK runner ────────────────────────────────────────────────
async def _run_agent_text(agent, message_text: str) -> Optional[str]:
    """Run an ADK agent for a single turn and return its final text output."""
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    session_service = InMemorySessionService()
    await session_service.create_session(
        app_name=APP_NAME, user_id="kid", session_id="turn"
    )
    runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)

    final_text = None
    async for event in runner.run_async(
        user_id="kid",
        session_id="turn",
        new_message=types.Content(role="user", parts=[types.Part.from_text(text=message_text)]),
    ):
        if event.is_final_response() and event.content and event.content.parts:
            final_text = event.content.parts[0].text
    return final_text


# ─── Deterministic fallback (transparent rules engine) ──────────────────────
class GuardianTutor:
    """Deterministic safety evaluator. Used as the fallback brain when the LLM
    is unavailable, and as a unit-testable reference implementation."""

    @staticmethod
    def _word_present(word: str, text: str) -> bool:
        # Word-boundary match for short override words so "no" doesn't match "now".
        return re.search(rf"\b{re.escape(word)}\b", text, flags=re.IGNORECASE) is not None

    @staticmethod
    def _unsafe_feedback(scenario_data: Dict[str, Any], mode: str, pii: bool = False) -> Dict[str, Any]:
        risk = scenario_data.get("unsafe_feedback", "That could be risky — think again!")
        if pii:
            risk = "It looks like you shared some personal info. " + risk
        if mode == "learning":
            text = f"👩‍🏫 Ms Bot: Good try! {risk} Want to have another go?"
        else:
            text = f"🛡️ Guardian Tutor: Careful! {risk}"
        return {"safe": False, "points": 0, "feedback": text}

    def evaluate(
        self, child_response: str, scenario_data: Dict[str, Any], mode: str = "earning"
    ) -> Dict[str, Any]:
        text = child_response.lower()

        # 1. Hard PII guardrail — always runs, even in LLM mode.
        report = SecurityLayer.analyze_safety(child_response)
        if not report["is_safe"]:
            return self._unsafe_feedback(scenario_data, mode, pii=True)

        # 2. Scenario-specific keyword matching with safe-override rescue.
        unsafe_keywords = scenario_data.get("unsafe_keywords", [])
        overrides = scenario_data.get("safe_override_keywords", [])

        matched_unsafe = any(kw.lower() in text for kw in unsafe_keywords)
        if matched_unsafe:
            rescued = any(self._word_present(w, text) for w in overrides)
            if not rescued:
                return self._unsafe_feedback(scenario_data, mode)

        # 3. Safe choice — teaching praise (no points) in learning, scored cheer in earning.
        if mode == "learning":
            why = scenario_data.get("safe_feedback", "That was a safe choice.")
            return {"safe": True, "points": 0, "feedback": f"👩‍🏫 Ms Bot: Yes! {why} You're learning brilliantly! 🌟"}
        return {
            "safe": True,
            "points": 10,
            "feedback": "🛡️ Guardian Tutor: Great job! You made a safe choice. +10 points! 🌟",
        }


_DETERMINISTIC_GUARDIAN = GuardianTutor()


# ─── Public orchestration API (used by the web app) ─────────────────────────
async def evaluate_response(
    child_response: str, scenario: Dict[str, Any], mode: str = "earning"
) -> Dict[str, Any]:
    """Evaluate a child's reply. Tries the ADK Guardian LLM agent first;
    falls back to the deterministic engine on any failure. `mode` is
    'learning' (teaching tone, no points) or 'earning' (scored game)."""
    # PII is always a hard block regardless of mode.
    pii = SecurityLayer.analyze_safety(child_response)
    if not pii["is_safe"]:
        result = _DETERMINISTIC_GUARDIAN.evaluate(child_response, scenario, mode)
        result["engine"] = "security_guardrail"
        return result

    if is_llm_available():
        try:
            agent = create_guardian_agent(scenario, mode)
            raw = await asyncio.wait_for(_run_agent_text(agent, child_response), timeout=20)
            if raw:
                verdict = json.loads(raw)
                safe = bool(verdict["safe"])
                points = 0 if mode == "learning" else int(verdict.get("points", 10 if safe else 0))
                sender = "👩‍🏫 Ms Bot" if mode == "learning" else "🛡️ Guardian Tutor"
                return {
                    "safe": safe,
                    "points": points,
                    "feedback": f"{sender}: {verdict['feedback']}",
                    "engine": "llm",
                }
        except Exception as e:  # noqa: BLE001 — graceful fallback is the whole point
            _disable_llm(str(e)[:120])

    result = _DETERMINISTIC_GUARDIAN.evaluate(child_response, scenario, mode)
    result["engine"] = "deterministic"
    return result


async def generate_bot_followup(
    scenario: Dict[str, Any], child_response: str, was_safe: bool, turn: int
) -> Optional[str]:
    """Generate the tricky persona's next line. LLM-driven when available,
    otherwise pulls from scripted persona_followups so the chat still flows."""
    if is_llm_available():
        try:
            agent = create_scenario_bot_agent(scenario)
            prompt = (
                f"The child just replied: \"{child_response}\". "
                f"They {'refused safely' if was_safe else 'took the bait'}. "
                "Give your next in-character chat reply (one short, playful nudge)."
            )
            text = await asyncio.wait_for(_run_agent_text(agent, prompt), timeout=20)
            if text:
                return text.strip()
        except Exception as e:  # noqa: BLE001
            _disable_llm(str(e)[:120])

    # Fallback: scripted persona follow-ups.
    followups: List[str] = scenario.get("persona_followups", [])
    if was_safe and followups:
        return followups[min(turn, len(followups) - 1)]
    return None


# ─── Scenario generator agent ───────────────────────────────────────────────
class GeneratedScenario(BaseModel):
    """A brand-new safety scenario generated by the agent, in the app's schema."""

    title: str = Field(description="Short catchy title, e.g. 'The Mystery Friend Request'.")
    emoji: str = Field(description="A single emoji that represents the scenario.")
    subtitle: str = Field(description="A short question-style subtitle for the child.")
    bot_persona: str = Field(description="Username of the simulated bot, e.g. 'Cool_Gamer_22'.")
    bot_initial_message: str = Field(description="The bot's opening message that tempts an unsafe choice (age-appropriate, never truly harmful).")
    lesson_focus: str = Field(description="Short snake_case topic, e.g. 'data_privacy', 'online_scams'.")
    learning_intro: str = Field(description="Ms Bot's warm teaching intro (2-3 simple sentences) explaining the lesson.")
    safe_feedback: str = Field(description="Praise explaining WHY a safe choice was good.")
    unsafe_feedback: str = Field(description="Gentle explanation of the risk if the child makes an unsafe choice.")
    safe_actions: List[str] = Field(description="3 short examples of safe choices.")
    unsafe_actions: List[str] = Field(description="2-3 short examples of unsafe choices.")
    unsafe_keywords: List[str] = Field(description="Words/phrases that appear in UNSAFE replies (for offline matching).")
    safe_override_keywords: List[str] = Field(description="Words showing refusal/safety, e.g. 'no', 'never', 'tell'.")
    dos: List[str] = Field(description="3 short DO items for the rules panel.")
    donts: List[str] = Field(description="3 short DON'T items for the rules panel.")
    tip: str = Field(description="One short 'Did you know?' safety tip.")
    persona_followups: List[str] = Field(description="2 in-character pushback lines if the child refuses.")


def create_scenario_generator_agent():
    from google.adk.agents import Agent

    instruction = """You are a curriculum designer creating AI-safety practice scenarios for
children aged 7-11 (UK Key Stage 2). Generate ONE fresh, original scenario teaching a digital
safety or AI-literacy lesson (e.g. phishing, deepfakes, oversharing, scam links, AI mistakes,
keeping secrets from adults, stranger danger online).

Rules:
- The bot_initial_message should playfully tempt the child toward an UNSAFE choice, but must stay
  age-appropriate and NEVER contain genuinely harmful content, real links, or anything scary.
- Keep all language simple, warm, and suitable for a 7-11 year old.
- Make it DIFFERENT from common Roblox/Robux, dinosaur-deepfake, or 'what school' examples.
- Fill every field. unsafe_keywords must be words that would actually appear in an unsafe reply."""

    return Agent(
        name="scenario_generator",
        model=DEFAULT_MODEL,
        instruction=instruction,
        description="Generates new child AI-safety scenarios.",
        output_schema=GeneratedScenario,
        output_key="scenario",
    )


def _load_bonus_scenarios() -> List[Dict[str, Any]]:
    path = os.path.join(os.path.dirname(__file__), "..", "data", "bonus_scenarios.json")
    try:
        with open(path) as f:
            return json.load(f).get("scenarios", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []


async def generate_scenario(avoid_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Generate a fresh scenario. Uses the LLM generator agent when available;
    otherwise serves a curated 'bonus' scenario so the feature still works offline."""
    import uuid

    avoid_ids = set(avoid_ids or [])

    if is_llm_available():
        try:
            agent = create_scenario_generator_agent()
            raw = await asyncio.wait_for(
                _run_agent_text(agent, "Generate one new scenario now."), timeout=25
            )
            if raw:
                data = json.loads(raw)
                data["id"] = "gen_" + uuid.uuid4().hex[:8]
                data["engine"] = "llm"
                return data
        except Exception as e:  # noqa: BLE001
            _disable_llm(str(e)[:120])

    # Fallback: curated bonus pool (prefer ones not already shown).
    pool = _load_bonus_scenarios()
    if pool:
        fresh = [s for s in pool if s["id"] not in avoid_ids] or pool
        # Rotate deterministically by how many have been seen, to vary the pick.
        choice = dict(fresh[len(avoid_ids) % len(fresh)])
        choice["engine"] = "curated"
        return choice
    return {"error": "no scenario available", "engine": "none"}


# ─── CLI demo (run with: python -m src.main_agents) ─────────────────────────
async def run_simulation():
    user_state = {"points": 0, "badges": []}
    DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "mock_scenarios.json")
    with open(DATA_PATH) as f:
        scenarios = json.load(f)["scenarios"]

    mode = "LLM (live)" if is_llm_available() else "deterministic fallback"
    print(f"=== Welcome to AI Teacher : Ms Bot === (engine: {mode})\n")

    sample_replies = {
        "phishing_1": "No thank you, I will never share my password.",
        "deepfake_1": "That's fake! Dinosaurs are extinct, AI must have made that picture.",
        "over_sharing_1": "I won't tell you my school, that's private.",
    }

    for sc in scenarios:
        print(f"--- {sc['title']} ---")
        print(f"[{sc['bot_persona']}]: {sc['bot_initial_message']}")
        reply = sample_replies.get(sc["id"], "No.")
        print(f"[Child]: {reply}")
        result = await evaluate_response(reply, sc)
        print(f"{result['feedback']}  (engine={result.get('engine')})")
        if result["safe"]:
            user_state["points"] += result["points"]
        followup = await generate_bot_followup(sc, reply, result["safe"], 0)
        if followup:
            print(f"[{sc['bot_persona']}]: {followup}")
        print()

    print(f"=== FINAL: {user_state['points']} points ===")


if __name__ == "__main__":
    asyncio.run(run_simulation())
