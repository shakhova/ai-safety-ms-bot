import json
import os
from typing import Dict, Any, List
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
mcp = FastMCP("AISandboxGamification")

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "mock_scenarios.json")

# In-memory gamification state
user_state = {
    "points": 0,
    "badges": []
}

def load_scenarios() -> Dict[str, Any]:
    with open(DATA_PATH, 'r') as f:
        return json.load(f)

@mcp.tool()
def fetch_scenario(topic: str) -> Dict[str, Any]:
    """
    Fetches a learning scenario based on the topic.
    Available topics: data_privacy, ai_literacy, data_protection
    """
    data = load_scenarios()
    for scenario in data.get("scenarios", []):
        if scenario.get("lesson_focus") == topic:
            return scenario
    return {"error": f"No scenario found for topic: {topic}"}

@mcp.tool()
def list_scenarios() -> List[str]:
    """
    Lists all available scenario titles.
    """
    data = load_scenarios()
    return [s.get("title") for s in data.get("scenarios", [])]


@mcp.tool()
def get_all_scenarios() -> List[Dict[str, Any]]:
    """
    Returns the full list of scenario objects (used to populate the app UI).
    """
    data = load_scenarios()
    return data.get("scenarios", [])

@mcp.tool()
def award_points(amount: int, reason: str) -> str:
    """
    Awards points to the user for safe actions.
    """
    user_state["points"] += amount
    return f"Awarded {amount} points for: {reason}. Total points: {user_state['points']}"

@mcp.tool()
def grant_badge(badge_name: str) -> str:
    """
    Grants a badge to the user.
    """
    if badge_name not in user_state["badges"]:
        user_state["badges"].append(badge_name)
        return f"Badge unlocked! 🏆 {badge_name}"
    return f"User already has badge: {badge_name}"

@mcp.tool()
def get_user_state() -> Dict[str, Any]:
    """
    Returns the current user points and badges.
    """
    return user_state

if __name__ == "__main__":
    mcp.run()
