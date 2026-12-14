"""How serious a detection is and when it becomes an alert. These are fixed, documented choices.

Severity describes how urgently an analyst should look. It is not a probability, and scores of
different detectors are never combined. "critical" is reserved for analysts and their rules.
"""

from typing import Any

from app.core.errors import AppError

POLICY_VERSION = "1"
ORDER = ("info", "low", "medium", "high", "critical")
MODEL_SEVERITY = {
    "DDoS": "high", "DoS": "high", "Botnet": "high", "Infiltration": "high",
    "Webattack": "medium", "Bruteforce": "medium", "Portscan": "low",
}
DEFAULT_ATTACK_SEVERITY = "medium"
LOW_CONFIDENCE = 0.70
ANOMALY_SEVERITY = "low"
GROUP_GAP_SECONDS = 900


def rank(severity: str) -> int:
    return ORDER.index(severity)


def highest(*severities: str) -> str:
    return max(severities, key=rank)


def model_severity(predicted: str, confidence: float) -> tuple[str, str]:
    """(severity, the reason in words)"""
    # Detailed labels such as DoS-Hulk are rated like their broad class.
    base = MODEL_SEVERITY.get(predicted.split("-")[0], DEFAULT_ATTACK_SEVERITY)
    if confidence >= LOW_CONFIDENCE:
        return base, f"Class '{predicted}' is rated {base}."
    lowered = ORDER[max(1, rank(base) - 1)]
    return lowered, f"Class '{predicted}' is rated {base}; confidence {confidence:.2f} is below {LOW_CONFIDENCE:.2f}, so it is rated {lowered}."


def creates_alert(severity: str) -> bool:
    return severity != "info"


def describe() -> dict[str, Any]:
    return {
        "version": POLICY_VERSION,
        "meaning": "Severity is the suggested urgency of a review. It is not a probability of an attack.",
        "severities": list(ORDER),
        "sources": {
            "model": f"Rated by predicted class, one level lower below {LOW_CONFIDENCE:.0%} confidence.",
            "anomaly": f"Always {ANOMALY_SEVERITY}: unusual traffic is not necessarily malicious. The score is kept separately.",
            "flow_rule": "The severity that the rule's author chose.",
            "window_rule": "The severity that the rule's author chose.",
            "behaviour": "Fixed per built-in check. These are heuristics, not attack signatures.",
            "statistic": "Always info. Statistics describe traffic and never create alerts.",
            "analyst_finding": "Set by the analyst in an investigation or incident. Detectors never create findings.",
        },
        "model_classes": {**MODEL_SEVERITY, "other attack classes": DEFAULT_ATTACK_SEVERITY},
        "alerts": {
            "created_for": "Every detection above info in an original capture analysis or a live session.",
            "not_created_for": "Replays, rule tests and validation runs. They are repeated or experimental processing.",
        },
        "grouping": {
            "same": ["capture or live session", "detector source", "detection type", "source address", "destination address"],
            "maximum_gap_seconds": GROUP_GAP_SECONDS,
            "note": "Alerts stay individual records. A shared attack class alone never joins alerts of different hosts.",
        },
    }


def check_severity(value: str) -> str:
    if value not in ORDER:
        raise AppError("invalid_severity", f"Choose one of {list(ORDER)}.", 422)
    return value
