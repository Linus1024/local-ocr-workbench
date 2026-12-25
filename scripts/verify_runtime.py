"""Verify that the active virtual environment matches its hardware profile."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]


def _distribution_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _check_task_center_imports() -> None:
    app_path = REPO_ROOT / "task-center" / "app.py"
    spec = importlib.util.spec_from_file_location("_task_center_runtime_check", app_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load task-center module: {app_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)


def verify(profile_id: str) -> dict[str, object]:
    profile_path = REPO_ROOT / "config" / "hardware" / f"{profile_id}.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    checks: list[dict[str, object]] = []
    details: dict[str, object] = {}

    def run(name: str, function) -> None:
        try:
            value = function()
            checks.append({"name": name, "ok": True, "detail": value})
        except Exception as exc:
            checks.append({"name": name, "ok": False, "detail": f"{type(exc).__name__}: {exc}"})

    run("mineru import", lambda: importlib.import_module("mineru").__name__)
    run("docvortex import", lambda: importlib.import_module("docvortex").__version__)
    run("task-center import", _check_task_center_imports)

    def import_onnxruntime() -> dict[str, object]:
        import onnxruntime as ort

        providers = list(ort.get_available_providers())
        details["onnxruntime_version"] = ort.__version__
        details["onnxruntime_providers"] = providers
        details["onnxruntime_distribution"] = _distribution_version("onnxruntime") or _distribution_version(
            "onnxruntime-directml"
        )
        if "CPUExecutionProvider" not in providers:
            raise RuntimeError(f"CPUExecutionProvider missing: {providers}")
        if profile_id == "amd-windows":
            if "DmlExecutionProvider" not in providers:
                raise RuntimeError(f"DmlExecutionProvider missing: {providers}")
            if _distribution_version("onnxruntime") is not None:
                raise RuntimeError("Conflicting CPU/CUDA onnxruntime distribution is installed")
            if _distribution_version("onnxruntime-directml") is None:
                raise RuntimeError("onnxruntime-directml distribution is missing")
        return {"version": ort.__version__, "providers": providers}

    run("onnxruntime", import_onnxruntime)

    if profile_id == "amd-windows":
        def check_no_cuda_stack() -> dict[str, object]:
            found = {
                name: importlib.util.find_spec(name) is not None
                for name in ("torch", "torchvision", "lmdeploy")
            }
            details.update({f"{name}_installed": value for name, value in found.items()})
            if any(found.values()):
                raise RuntimeError(f"AMD profile contains forbidden CUDA/full packages: {found}")
            return found

        def check_llama_vulkan() -> str:
            package = importlib.import_module("mineru_llama_cpp")
            root = Path(package.__file__).resolve().parent
            dll = root / "bin" / "ggml-vulkan.dll"
            if not dll.is_file():
                raise FileNotFoundError(dll)
            details["mineru_llama_cpp_version"] = _distribution_version("mineru-llama-cpp")
            return str(dll)

        run("AMD has no CUDA stack", check_no_cuda_stack)
        run("llama.cpp Vulkan backend", check_llama_vulkan)
    else:
        def check_cuda() -> dict[str, object]:
            import torch

            available = bool(torch.cuda.is_available())
            details["torch_version"] = torch.__version__
            details["torch_cuda_version"] = torch.version.cuda
            details["torch_cuda_available"] = available
            if not available:
                raise RuntimeError("torch.cuda.is_available() is False")
            if importlib.util.find_spec("lmdeploy") is None:
                raise ModuleNotFoundError("lmdeploy")
            return {"torch": torch.__version__, "cuda": torch.version.cuda}

        run("NVIDIA CUDA and LMDeploy", check_cuda)

    ok = all(bool(item["ok"]) for item in checks)
    return {
        "ok": ok,
        "profile": profile_id,
        "display_name": profile.get("display_name", profile_id),
        "checks": checks,
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True, choices=("nvidia-cuda", "amd-windows"))
    args = parser.parse_args()
    result = verify(args.profile)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
