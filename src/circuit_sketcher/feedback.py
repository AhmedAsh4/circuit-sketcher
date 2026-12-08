"""Online feedback: what a Quick Fix run achieved, written to its LangSmith root run."""
import logging
import os

from langsmith import Client

from .circuit.schema import Issue
from .graph.state import Verdict

logger = logging.getLogger(__name__)

_OFF = ("", "0", "false")


def _tracing_on() -> bool:
    return os.environ.get("LANGSMITH_TRACING", "").strip().lower() not in _OFF


def record_feedback(run_id: str | None, verdict: Verdict, fault_codes_before: set[str],
                    issues_after: list[Issue], client=None) -> None:
    """Score a finished fix on its root run: fault_fixed, rules_clean and verified, each 0 or 1.

    Does nothing without a run id or with tracing off, and never raises.
    """
    if run_id is None or not _tracing_on():
        return
    codes_after = {i.code for i in issues_after}
    scores = {
        "fault_fixed": int(not fault_codes_before & codes_after),
        "rules_clean": int(all(i.severity != "error" for i in issues_after)),
        "verified": int(verdict == "pass"),
    }
    try:
        client = client or Client()
        for key, score in scores.items():
            client.create_feedback(run_id, key, score=score)
    except Exception:
        # Deliberate swallow: feedback is a side channel and must never break the user's run.
        logger.warning("could not record feedback on run %s", run_id, exc_info=True)
