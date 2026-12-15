"""Offline Confidence and Gradio callback tests."""

import io
import logging
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from openfeature.exception import ErrorCode
from openfeature.flag_evaluation import FlagEvaluationDetails, Reason
from openfeature.provider import ProviderStatus

from check_confidence import SafeSdkLog

with patch("dotenv.load_dotenv"):
    from find_the_moment import feature_flags as flags

CONFIG = {
    "CONFIDENCE_CLIENT_SECRET": "fake-secret",
    "CONFIDENCE_ENCRYPTION_KEY": "",
    "CONFIDENCE_FLAG_NAME": "test-ranking",
    "CONFIDENCE_USER_ID": "test-user",
}


class FlagTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CONFIG))
        self.enterContext(patch.object(flags, "_started", False))
        self.enterContext(patch.object(flags, "_client", None))
        self.provider = self.enterContext(patch("confidence.ConfidenceProvider"))
        self.register = self.enterContext(patch("openfeature.api.set_provider"))
        self.shutdown = self.enterContext(patch("atexit.register"))
        self.client = self.enterContext(patch("openfeature.api.get_client")).return_value
        self.client.get_provider_status.return_value = ProviderStatus.READY
        self.evaluate = self.client.get_boolean_details
        self.evaluate.return_value = FlagEvaluationDetails(
            "test-ranking.enabled", True, reason=Reason.TARGETING_MATCH
        )

    def test_enabled_and_context(self):
        self.assertEqual(flags.default_selection(), flags.AUTO)
        result = flags.resolve_search_method("different-user")
        self.assertEqual((result.method, result.source), ("Hybrid + reranker", "Confidence"))
        self.assertEqual(self.evaluate.call_args.args, ("test-ranking.enabled",))
        kwargs = self.evaluate.call_args.kwargs
        self.assertIs(kwargs["default_value"], True)
        context = kwargs["evaluation_context"]
        self.assertEqual(context.targeting_key, "different-user")
        self.assertEqual(context.attributes, {"user_id": "different-user"})

    def test_disabled_and_provider_reuse(self):
        flags.resolve_search_method("user")
        self.evaluate.return_value = FlagEvaluationDetails(
            "test-ranking.enabled", False, reason=Reason.TARGETING_MATCH
        )
        result = flags.resolve_search_method("user")
        self.assertEqual((result.method, result.source), ("Hybrid", "Confidence"))
        self.provider.assert_called_once()
        self.register.assert_called_once_with(self.provider.return_value)
        self.shutdown.assert_called_once()
        self.assertEqual(self.evaluate.call_count, 2)

    def assert_fallback(self):
        result = flags.resolve_search_method("user")
        self.assertEqual((result.method, result.source), ("Hybrid + reranker", "fallback"))

    def test_encrypted_provider_and_diagnostics(self):
        os.environ["CONFIDENCE_ENCRYPTION_KEY"] = "dummy-key"
        self.client.provider.get_status.return_value = ProviderStatus.READY
        diagnostics = flags.Diagnostics()
        result = flags.resolve_search_method("user", diagnostics=diagnostics)
        self.assertEqual(result.source, "Confidence")
        self.assertEqual(self.provider.call_args.kwargs["encryption_key"], "dummy-key")
        self.assertEqual(self.provider.call_args.kwargs["client_secret"], "fake-secret")
        self.assertEqual(diagnostics.provider, "READY")
        self.assertEqual(diagnostics.openfeature, "READY")
        self.assertEqual(diagnostics.evaluation_error, "none")

    def test_sync_failure_can_differ_from_openfeature_status(self):
        self.client.provider.get_status.return_value = ProviderStatus.NOT_READY
        self.evaluate.return_value = FlagEvaluationDetails(
            "test-ranking.enabled",
            True,
            reason=Reason.ERROR,
            error_code=ErrorCode.GENERAL,
            error_message="fake-secret",
        )
        diagnostics = flags.Diagnostics()
        result = flags.resolve_search_method("user", diagnostics=diagnostics)
        self.assertEqual(result.source, "fallback")
        self.assertEqual(diagnostics.provider, "NOT_READY")
        self.assertEqual(diagnostics.openfeature, "READY")
        self.assertEqual(diagnostics.evaluation_error, "GENERAL")
        self.assertNotIn("fake-secret", repr(diagnostics))

    def test_diagnostics_omit_exception_messages(self):
        self.provider.side_effect = ModuleNotFoundError("fake-secret")
        diagnostics = flags.Diagnostics()
        with self.assertLogs(flags.logger):
            result = flags.resolve_search_method("user", diagnostics=diagnostics)
        self.assertEqual(result.source, "fallback")
        self.assertEqual(diagnostics.exception, "ModuleNotFoundError")
        self.assertNotIn("fake-secret", repr(diagnostics))

    def test_debug_logs_only_status_and_exception_type(self):
        handler = SafeSdkLog()
        output = io.StringIO()
        with redirect_stdout(output):
            handler.emit(
                logging.LogRecord(
                    "httpx",
                    logging.INFO,
                    "",
                    0,
                    'HTTP Request: %s %s "%s %d %s"',
                    ("GET", "sensitive-identifier", "HTTP/1.1", 403, "fake-secret"),
                    None,
                )
            )
            handler.emit(
                logging.LogRecord(
                    "confidence.provider",
                    logging.WARNING,
                    "",
                    0,
                    "failed: %s",
                    (ValueError("fake-secret"),),
                    None,
                )
            )
        self.assertEqual(
            output.getvalue().splitlines(), ["Sync HTTP status: 403", "SDK exception: ValueError"]
        )

    def test_missing_secret(self):
        del os.environ["CONFIDENCE_CLIENT_SECRET"]
        self.assertEqual(flags.default_selection(), "Hybrid + reranker")
        self.assert_fallback()
        self.provider.assert_not_called()

    def test_initialization_error(self):
        self.register.side_effect = RuntimeError("fake-secret")
        with self.assertLogs(flags.logger, level="INFO") as logs:
            self.assert_fallback()
            self.assert_fallback()
        self.assertNotIn("fake-secret", str(logs.output))
        self.register.assert_called_once()
        self.evaluate.assert_not_called()

    def test_slow_start_can_recover(self):
        self.client.get_provider_status.return_value = ProviderStatus.NOT_READY
        with patch.object(flags, "_READY_TIMEOUT", 0):
            self.assert_fallback()
        self.evaluate.assert_not_called()
        self.client.get_provider_status.return_value = ProviderStatus.READY
        self.assertEqual(flags.resolve_search_method("user").source, "Confidence")
        self.provider.assert_called_once()

    def test_evaluation_error(self):
        self.evaluate.side_effect = RuntimeError()
        with self.assertLogs(flags.logger):
            self.assert_fallback()

    def test_sdk_default_is_not_a_match(self):
        for reason, code in [(Reason.ERROR, ErrorCode.GENERAL), (Reason.DEFAULT, None)]:
            self.evaluate.return_value = FlagEvaluationDetails(
                "test-ranking.enabled", False, reason=reason, error_code=code
            )
            self.assert_fallback()


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CONFIG))
        # Avoid Gradio telemetry and SQLite creation during callback tests.
        with patch.dict(sys.modules, {"gradio": Mock()}), patch("find_the_moment.engine.Engine"):
            from find_the_moment import web

        self.web = web
        self.engine = self.enterContext(patch.object(web, "ENGINE"))
        self.engine.search.return_value = ([], 0, [])
        self.enterContext(patch.object(web, "open_result", return_value=()))
        self.resolve = self.enterContext(patch.object(flags, "resolve_search_method"))
        self.resolve.return_value = flags.Ranking(False, "Confidence")

    def search(self, mode, method):
        result = self.web.search("query", ["id"], mode, method, 6, 5, "Explanation", 3)
        return self.engine.search.call_args.args[3], result[3]

    def test_manual(self):
        for method in self.web.SEARCH_METHODS:
            self.assertEqual(self.search("Spoken content", method)[0], method)
        self.resolve.assert_not_called()

    def test_sounds(self):
        method, message = self.search("Sounds", flags.AUTO)
        self.assertIn(method, self.web.SEARCH_METHODS)
        self.assertNotIn("Speech ranking", message)
        self.resolve.assert_not_called()

    def test_model_failure_shows_actual_method(self):
        self.resolve.return_value = flags.Ranking(True, "Confidence")
        self.engine.search.return_value = (
            [],
            0,
            ["Reranker unavailable; returned hybrid retrieval results."],
        )
        method, message = self.search("Spoken content", flags.AUTO)
        self.assertEqual(method, "Hybrid + reranker")
        self.assertIn("Speech ranking: Hybrid (reranker unavailable)", message)

    def test_auto(self):
        for mode in ("Both", "Spoken content"):
            method, message = self.search(mode, flags.AUTO)
            self.assertEqual(method, "Hybrid")
            self.assertIn("Speech ranking: Hybrid (Confidence)", message)
            self.resolve.assert_called_with("test-user")
