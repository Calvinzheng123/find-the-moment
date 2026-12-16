"""Resolve the single-owner speech ranking choice with Spotify Confidence."""

import atexit
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(ENV_FILE, override=False)

AUTO = "Auto (Confidence)"
DEFAULT_METHOD = "Hybrid + reranker"
_READY_TIMEOUT = 3.0
_lock = threading.Lock()
_started = False
_client = None
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Ranking:
    enabled: bool
    source: str

    @property
    def method(self) -> str:
        return DEFAULT_METHOD if self.enabled else "Hybrid"


def flag_name() -> str:
    return os.getenv("CONFIDENCE_FLAG_NAME", "ftm-search-reranker").strip()


def user_id() -> str:
    return os.getenv("CONFIDENCE_USER_ID", "ftm-local-test").strip()


def default_selection() -> str:
    if os.getenv("CONFIDENCE_CLIENT_SECRET", "").strip() and flag_name() and user_id():
        return AUTO
    return DEFAULT_METHOD


@dataclass
class Diagnostics:
    """Non-sensitive fields for the standalone check only."""

    exception: str = "none"
    provider: str = "not started"
    openfeature: str = "not started"
    evaluation_error: str = "not evaluated"
    timed_out: bool = False


def _get_client(secret: str, diagnostics: Diagnostics | None):
    global _started, _client
    with _lock:
        if _started:
            return _client
        _started = True
        from confidence import ConfidenceProvider
        from confidence.flag_logger import NoOpFlagLogger
        from openfeature import api
        from openfeature.provider import ProviderStatus

        provider = ConfidenceProvider(
            client_secret=secret,
            encryption_key=os.getenv("CONFIDENCE_ENCRYPTION_KEY", "").strip() or None,
            disable_exposure_collection=True,
            flag_logger=NoOpFlagLogger(),
        )
        api.set_provider(provider)
        atexit.register(api.shutdown)
        _client = api.get_client()
        # Registration is asynchronous. Only the first search waits for initial sync.
        deadline = time.monotonic() + _READY_TIMEOUT
        while _client.get_provider_status() == ProviderStatus.NOT_READY:
            if time.monotonic() >= deadline:
                if diagnostics is not None:
                    diagnostics.timed_out = True
                return None
            time.sleep(0.05)
        return _client


def resolve_search_method(user_id: str, *, diagnostics: Diagnostics | None = None) -> Ranking:
    """Return the effective Boolean and its provenance, including SDK defaults."""
    result = Ranking(True, "fallback")
    secret = os.getenv("CONFIDENCE_CLIENT_SECRET", "").strip()
    name = flag_name()
    try:
        if secret and name and user_id:
            client = _get_client(secret, diagnostics)
            if diagnostics is not None and _client is not None:
                diagnostics.openfeature = _client.get_provider_status().name
                diagnostics.provider = _client.provider.get_status().name
            if client is not None:
                from openfeature.evaluation_context import EvaluationContext
                from openfeature.flag_evaluation import Reason

                details = client.get_boolean_details(
                    f"{name}.enabled",
                    default_value=True,
                    evaluation_context=EvaluationContext(
                        targeting_key=user_id, attributes={"user_id": user_id}
                    ),
                )
                if diagnostics is not None:
                    diagnostics.evaluation_error = (
                        details.error_code.name if details.error_code else "none"
                    )
                if (
                    details.error_code is None
                    and details.reason == Reason.TARGETING_MATCH
                    and isinstance(details.value, bool)
                ):
                    result = Ranking(details.value, "Confidence")
    except Exception as exc:
        if diagnostics is not None:
            diagnostics.exception = type(exc).__name__
        # SDK exceptions may contain sensitive request data.
        logger.warning("Confidence ranking unavailable")
    logger.info("Speech ranking: %s (%s)", result.method, result.source)
    return result


def suggestions_enabled():
    """An independent local switch, optionally overridden by a configured flag."""
    local = os.getenv("FTM_SHOW_SUGGESTIONS", "true").lower() not in {"0", "false", "no", "off"}
    name = os.getenv("CONFIDENCE_SUGGESTIONS_FLAG_NAME", "").strip()
    secret = os.getenv("CONFIDENCE_CLIENT_SECRET", "").strip()
    if name and secret and user_id():
        try:
            from openfeature.evaluation_context import EvaluationContext
            from openfeature.flag_evaluation import Reason

            client = _get_client(secret, None)
            if client is not None:
                details = client.get_boolean_details(
                    name + ".enabled",
                    default_value=local,
                    evaluation_context=EvaluationContext(
                        targeting_key=user_id(), attributes={"user_id": user_id()}
                    ),
                )
                if (
                    details.error_code is None
                    and details.reason == Reason.TARGETING_MATCH
                    and isinstance(details.value, bool)
                ):
                    return details.value
        except Exception:
            logger.warning("Suggestion flag unavailable")
    return local
