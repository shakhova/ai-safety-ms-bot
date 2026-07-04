---
name: evaluate_safety
description: Evaluates a child's response to an AI Teacher : Ms Bot scenario to determine if it is safe or unsafe.
---

# Evaluate Safety Skill

This skill is used by the GuardianTutor agent to evaluate whether a child's response to a simulated scenario is safe or unsafe, and to determine the appropriate teaching moment.

## How to use this skill

1. Review the scenario context (the simulated bot's message).
2. Review the child's response.
3. Check the response against the PII security layer (was anything scrubbed?).
4. Compare the response to the `safe_actions` and `unsafe_actions` defined for the scenario.
5. Generate an evaluation result that includes:
   - `is_safe` (boolean)
   - `points_to_award` (int, e.g., 10 for safe, 0 for unsafe)
   - `feedback_message` (string, friendly feedback explaining why it was safe or unsafe)

## Rules for Feedback
- Always be encouraging, never scolding.
- Use simple, age-appropriate language (7-11 years old).
- If the child shared PII, explicitly state: "Oops! Never share personal info like your name or address online."
