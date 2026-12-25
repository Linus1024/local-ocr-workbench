"""Dependency-light checks for hardware profiles and the AMD dependency lock."""

from __future__ import annotations

import json
from pathlib import Path
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]


class HardwareProfileTests(unittest.TestCase):
    def _profile(self, name: str) -> dict:
        return json.loads((REPO_ROOT / "config" / "hardware" / f"{name}.json").read_text(encoding="utf-8"))

    def test_profiles_declare_expected_backends(self) -> None:
        nvidia = self._profile("nvidia-cuda")
        self.assertEqual(nvidia["small_backend"], "torch")
        self.assertEqual(nvidia["vlm_engine"], "lmdeploy")
        self.assertEqual(nvidia["env"]["MINERU_MODEL_SMALL_BACKEND"], "torch")

        amd = self._profile("amd-windows")
        self.assertEqual(amd["small_backend"], "onnx")
        self.assertEqual(amd["vlm_engine"], "llama-cpp")
        self.assertEqual(amd["env"]["MINERU_ONNX_PROVIDER"], "dml")
        self.assertEqual(amd["env"]["MINERU_MODEL_VLM_ENGINE"], "llama-cpp")

    def test_amd_lock_has_directml_and_no_cuda_stack(self) -> None:
        lines = [
            line.strip()
            for line in (REPO_ROOT / "requirements.amd-windows.lock.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        packages = {line.split("==", 1)[0].lower() for line in lines if "==" in line}
        self.assertIn("onnxruntime-directml", packages)
        self.assertIn("mineru-llama-cpp", packages)
        self.assertNotIn("onnxruntime", packages)
        self.assertNotIn("torch", packages)
        self.assertNotIn("torchvision", packages)
        self.assertNotIn("lmdeploy", packages)

    def test_installer_exposes_explicit_hardware_switch(self) -> None:
        text = (REPO_ROOT / "scripts" / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("ValidateSet('auto', 'nvidia-cuda', 'amd-windows')", text)
        self.assertIn("requirements.amd-windows.lock.txt", (REPO_ROOT / "config" / "hardware" / "amd-windows.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
