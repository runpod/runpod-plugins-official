"""Unit tests for the pure helpers in scripts/test_endpoint.py (no network, no openai SDK)."""

import importlib.util
import io
import os
import pathlib
import sys
import types
import unittest
from contextlib import redirect_stderr
from unittest.mock import Mock, patch

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "test_endpoint.py"
spec = importlib.util.spec_from_file_location("test_endpoint", SCRIPT)
te = importlib.util.module_from_spec(spec)
spec.loader.exec_module(te)


class CredentialDestination(unittest.TestCase):
    def test_gateway_and_pod_keys_have_separate_destinations(self):
        gateways = ["https://abc.api.runpod.ai/v1", "https://api.runpod.ai/v2/abc/openai/v1/"]
        pods = ["https://abc-8000.proxy.runpod.net/v1", "http://127.0.0.1:8000/v1"]
        for url in gateways + pods:
            for pod_key in (True, False):
                with self.subTest(url=url, pod_key=pod_key):
                    self.assertEqual(te.valid_destination(url, pod_key=pod_key), (url in pods) == pod_key)

    def test_cli_blocks_reused_account_key_before_client_setup(self):
        argv = ["test_endpoint", "--base-url", "https://abc-8000.proxy.runpod.net/v1",
                "--api-key-env", "VLLM_API_KEY", "--model", "example"]
        keys = {"VLLM_API_KEY": "fixture-private-value", "RUNPOD_API_KEY": "fixture-private-value"}
        stderr = io.StringIO()
        with patch.object(sys, "argv", argv), patch.dict(os.environ, keys, clear=True), redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as error:
                te.main()
        self.assertEqual(error.exception.code, 2)
        self.assertIn("separate Pod key", stderr.getvalue())
        self.assertNotIn("fixture-private-value", stderr.getvalue())

    def test_cli_configures_transport_to_refuse_redirects(self):
        httpx = Mock()
        openai = Mock()
        openai.OpenAI.side_effect = RuntimeError("stop before network")
        argv = ["test_endpoint", "--base-url", "https://abc.api.runpod.ai/v1", "--model", "example"]
        with patch.object(sys, "argv", argv), patch.dict(os.environ, {"RUNPOD_API_KEY": "fixture"}), patch.dict(
            sys.modules, {"httpx": httpx, "openai": openai}
        ):
            with self.assertRaisesRegex(RuntimeError, "stop before network"):
                te.main()
        httpx.Client.assert_called_once_with(follow_redirects=False)
        self.assertIs(openai.OpenAI.call_args.kwargs["http_client"], httpx.Client.return_value)

    def test_rejects_other_destinations(self):
        for url in ("https://other.example/v1", "https://abc.api.runpod.ai.other.example/v1",
                    "https://api.runpod.ai@other.example/v1", "http://abc.api.runpod.ai/v1",
                    "https://abc.api.runpod.ai:8443/v1", "https://abc.api.runpod.ai/v1?x=1",
                    "https://abc.api.runpod.ai/v1#frag", "https://api.runpod.ai/v2/../openai/v1"):
            for pod_key in (True, False):
                with self.subTest(url=url, pod_key=pod_key):
                    self.assertFalse(te.valid_destination(url, pod_key=pod_key))


class ReasoningOf(unittest.TestCase):
    def test_reads_reasoning(self):
        self.assertEqual(te.reasoning_of(types.SimpleNamespace(reasoning="think")), "think")

    def test_falls_back_to_reasoning_content(self):
        self.assertEqual(te.reasoning_of(types.SimpleNamespace(reasoning_content="old")), "old")

    def test_reasoning_wins_over_reasoning_content(self):
        obj = types.SimpleNamespace(reasoning="new", reasoning_content="old")
        self.assertEqual(te.reasoning_of(obj), "new")

    def test_empty_when_absent_or_none(self):
        self.assertEqual(te.reasoning_of(types.SimpleNamespace()), "")
        self.assertEqual(te.reasoning_of(types.SimpleNamespace(reasoning=None, reasoning_content=None)), "")


class ToolCallOk(unittest.TestCase):
    def test_valid_call(self):
        self.assertTrue(te.tool_call_ok("get_weather", '{"city": "Reykjavik"}'))

    def test_city_match_is_case_insensitive_substring(self):
        self.assertTrue(te.tool_call_ok("get_weather", '{"city": "reykjavik, Iceland", "unit": "c"}'))

    def test_malformed_json(self):
        self.assertFalse(te.tool_call_ok("get_weather", "not JSON: Reykjavik"))

    def test_none_arguments(self):
        self.assertFalse(te.tool_call_ok("get_weather", None))

    def test_wrong_key(self):
        self.assertFalse(te.tool_call_ok("get_weather", '{"wrong_key": "Reykjavik"}'))

    def test_non_object_json(self):
        self.assertFalse(te.tool_call_ok("get_weather", '["Reykjavik"]'))

    def test_non_string_city(self):
        self.assertFalse(te.tool_call_ok("get_weather", '{"city": 42}'))

    def test_wrong_function(self):
        self.assertFalse(te.tool_call_ok("get_time", '{"city": "Reykjavik"}'))


if __name__ == "__main__":
    unittest.main()
