# Changelog

## v0.2.0 - AMD Windows support

- Add declarative `nvidia-cuda` and `amd-windows` hardware profiles.
- Add `install.ps1 -Hardware auto|nvidia-cuda|amd-windows`.
- Build and validate a candidate `.venv` before switching profiles; preserve
  model caches, task records, and OCR output.
- Add an AMD dependency lock based on ONNX Runtime DirectML and Vulkan-enabled
  `mineru-llama-cpp`, without Torch, CUDA, or LMDeploy.
- Add per-model DirectML-to-CPU fallback for ONNX sessions.
- Add `MINERU_LLAMA_GPU_LAYERS` for llama.cpp Vulkan offload control.
- Add GPU/Vulkan probing and runtime verification scripts.
- Expose the active hardware backend through `/api/health`, `/api/hardware`,
  `run/hardware-status.json`, and the task-center header.

## v0.1.x

- Initial local MinerU workbench with persistent task center, task recovery,
  side-by-side source/Markdown reading, image OCR selection, and v5
  layout-preserving PDF export.
