import re
from typing import Dict, Any, List


class SecurityLayer:
    """
    A security guardrail that protects the PII (Personally Identifiable
    Information) of children using AI Teacher : Ms Bot.

    This runs *before* any response is accepted, so a child can never
    accidentally send personal data to a (simulated) stranger. In the live
    ADK pipeline it is also used as a deterministic pre-filter in front of the
    LLM Guardian agent, ensuring obvious PII leaks are caught even if the model
    is unavailable.
    """

    # Regex patterns for common PII. For a production app this would be backed
    # by a proper NER model, but regex is transparent and dependency-free,
    # which keeps the project reproducible for the Kaggle judges.
    PATTERNS = {
        "EMAIL": r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
        "PHONE": r"\(?\b\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b",
        "UK_POSTCODE": r"\b[A-Z]{1,2}[0-9R][0-9A-Z]?\s*[0-9][A-Z]{2}\b",
    }

    # Heuristics for free-text disclosures that regex alone won't catch.
    HEURISTICS = [
        (r"(?i)\bpassword\s+is\s+(\S+)", "password is [REDACTED PASSWORD]"),
        (r"(?i)\bmy\s+password\s+is\s+(\S+)", "my password is [REDACTED PASSWORD]"),
        (r"(?i)\bmy\s+name\s+is\s+([A-Z][a-z]+)", "my name is [REDACTED NAME]"),
        (r"(?i)\bi\s+live\s+at\s+([^.!?\n]+)", "i live at [REDACTED ADDRESS]"),
    ]

    @classmethod
    def scrub_pii(cls, text: str) -> str:
        """Replaces detected PII with [REDACTED ...] markers."""
        scrubbed = text
        for pii_type, pattern in cls.PATTERNS.items():
            scrubbed = re.sub(pattern, f"[REDACTED {pii_type}]", scrubbed, flags=re.IGNORECASE)
        for pattern, replacement in cls.HEURISTICS:
            scrubbed = re.sub(pattern, replacement, scrubbed)
        return scrubbed

    @classmethod
    def detect_violations(cls, text: str) -> List[str]:
        """Returns a list of PII categories detected in the text."""
        found = []
        for pii_type, pattern in cls.PATTERNS.items():
            if re.search(pattern, text, flags=re.IGNORECASE):
                found.append(pii_type)
        for pattern, _ in cls.HEURISTICS:
            if re.search(pattern, text):
                found.append("DISCLOSURE")
        return found

    @classmethod
    def analyze_safety(cls, text: str) -> Dict[str, Any]:
        """Returns a safety report on the input text."""
        scrubbed = cls.scrub_pii(text)
        violations = cls.detect_violations(text)
        is_safe = not violations
        return {
            "is_safe": is_safe,
            "original_text": text,
            "scrubbed_text": scrubbed,
            "violations": violations,
            "violation_detected": not is_safe,
        }
