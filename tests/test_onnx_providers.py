"""Regression tests for ONNX DirectML/CUDA selection and CPU fallback."""

from __future__ import annotations

import importlib.util
from unittest import mock
import unittest


if importlib.util.find_spec("mineru") is None:
    raise unittest.SkipTest("MinerU must be installed for ONNX provider tests")

from mineru.model.runtime import onnx as onnx_runtime


class _FakeSession:
    def __init__(self, providers: list[str]) -> None:
        self._providers = providers

    def get_providers(self) -> list[str]:
        return list(self._providers)


class OnnxProviderTests(unittest.TestCase):
    def test_directml_is_selected_before_cpu(self) -> None:
        providers = onnx_runtime.select_ort_providers(
            "dml",
            available=["DmlExecutionProvider", "CPUExecutionProvider"],
        )
        self.assertEqual([name for name, _ in providers], ["DmlExecutionProvider", "CPUExecutionProvider"])

    def test_missing_accelerator_falls_back_to_cpu(self) -> None:
        providers = onnx_runtime.select_ort_providers("dml", available=["CPUExecutionProvider"])
        self.assertEqual([name for name, _ in providers], ["CPUExecutionProvider"])

    def test_invalid_provider_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            onnx_runtime.select_ort_providers("metal", available=["CPUExecutionProvider"])

    def test_directml_session_failure_falls_back_to_cpu(self) -> None:
        calls: list[list[str]] = []

        def fake_session(_path, *, sess_options, providers):
            del sess_options
            names = [name for name, _ in providers]
            calls.append(names)
            if "DmlExecutionProvider" in names:
                raise RuntimeError("DirectML graph compilation failed")
            return _FakeSession(names)

        with (
            mock.patch.object(
                onnx_runtime.ort,
                "get_available_providers",
                return_value=["DmlExecutionProvider", "CPUExecutionProvider"],
            ),
            mock.patch.object(onnx_runtime.ort, "InferenceSession", side_effect=fake_session),
        ):
            session = onnx_runtime._create_session_with_fallback(
                "model.onnx",
                onnx_runtime.ort.SessionOptions(),
                "dml",
                context="test",
            )
        self.assertEqual(
            calls,
            [
                ["DmlExecutionProvider", "CPUExecutionProvider"],
                ["CPUExecutionProvider"],
            ],
        )
        self.assertEqual(session.get_providers(), ["CPUExecutionProvider"])


if __name__ == "__main__":
    unittest.main()
