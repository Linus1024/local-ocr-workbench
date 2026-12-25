# Local OCR Workbench for MinerU

English | [简体中文](README.zh-CN.md)

Windows-first local OCR workspace built on **MinerU 4.0.12**. It adds persistent
task management, result recovery, source/OCR comparison, image text selection,
and layout-preserving PDF export.

This repository contains source code and upstream patches only. It does **not**
include Python runtimes, model weights, user documents, databases, or generated
OCR output.

## Features

- Local-only MinerU WebUI and API on `127.0.0.1`
- Persistent SQLite task center independent of browser lifetime
- Cancel and delete tasks; open source/result folders
- Restore the complete native Gradio result page from the task list
- Recover complete local Gradio runs when the API job listing has been reset
- Automatic recovery-page fallback for large result payloads
- PDF.js source preview beside Markdown/JSON results
- Image OCR viewer with a selectable text layer and text sidebar
- Layout-preserving PDF export from OCR structure
- Source-page aspect-ratio preservation without forced A4 conversion
- Document-wide body typography with formula-aware line breaking before scaling
- Explicit OCR line-break preservation in original-layout text blocks
- Directory hierarchy recovery for OCR index blocks without child bounding boxes
- Embedded CJK formula font fallback
- Hardware profiles for NVIDIA CUDA and AMD Windows (DirectML + Vulkan)

## Requirements

- Windows 10 or 11 x64
- NVIDIA GPU with a recent driver, or AMD Radeon GPU with Vulkan support
- Git for applying upstream patches
- [uv](https://docs.astral.sh/uv/) 0.13.4 or a compatible release
- Network access for the first dependency and model download
- At least 15 GB free disk space

Supported hardware profiles:

| Profile | Small models | VLM | Requirements |
|---|---|---|---|
| `nvidia-cuda` | PyTorch CUDA | LMDeploy | NVIDIA driver, CUDA 12.8 build |
| `amd-windows` | ONNX Runtime DirectML | llama.cpp Vulkan | Vulkan-capable AMD driver; RX 6800 tested |

The pinned runtime targets:

- Python 3.12.15
- MinerU 4.0.12
- DocVortex 0.5.16
- NVIDIA: PyTorch 2.11.0+cu128 and LMDeploy 0.17.0
- AMD: ONNX Runtime DirectML 1.24.4 and `mineru-llama-cpp` Vulkan

## Install

```powershell
git clone https://github.com/Linus1024/local-ocr-workbench.git
cd local-ocr-workbench
.\scripts\install.ps1
```

`install.ps1` detects the active GPU by default. Use an explicit profile when
needed:

```powershell
.\scripts\install.ps1 -Hardware nvidia-cuda
.\scripts\install.ps1 -Hardware amd-windows
```

Only one hardware profile is active in `.venv` at a time. Switching profiles
rebuilds `.venv` only after the candidate environment passes validation; model
caches, task records, and OCR output are preserved. Stop MinerU before changing
profiles.

The installer:

1. Installs a project-local CPython 3.12.15 runtime.
2. Selects the NVIDIA or AMD hardware profile and creates a candidate `.venv`.
3. Applies the MinerU and DocVortex patches.
4. Verifies the ONNX/DirectML or CUDA runtime and Vulkan availability.
5. Atomically replaces `.venv`, writes the active profile and MinerU config.
6. Downloads and verifies the profile-specific Standard models.

To install dependencies only:

```powershell
.\scripts\install.ps1 -SkipModels
```

## Run

Double-click `启动 MinerU.cmd`, or run:

```powershell
.\scripts\start.ps1
```

Default endpoints:

- MinerU WebUI: `http://127.0.0.1:7860`
- Task center: `http://127.0.0.1:7871`

Stop both services with `停止 MinerU.cmd` or `.\scripts\stop.ps1`.

The task-center header shows the active backend, for example
`AMD · DirectML + Vulkan` or `NVIDIA · CUDA + LMDeploy`. If DirectML or a
specific model initialization fails, ONNX execution falls back to CPU for that
session and the status is logged.

## Repository Layout

```text
task-center/       Persistent FastAPI task center and frontend
scripts/           Install, patch, start, stop, and maintenance scripts
patches/           Reviewable patches against MinerU and DocVortex
assets/fonts/      Local CJK formula fallback and font license notice
config/            Configuration templates and NVIDIA/AMD hardware profiles
requirements.*     Pinned NVIDIA and AMD dependency locks
tests/             Dependency-light regression tests and synthetic PDF fixture
docs/              Architecture, testing, and troubleshooting notes
CHANGELOG.md       Version history
```

## Privacy and Security

- Both HTTP services bind only to loopback.
- No cloud OCR, remote LLM post-processing, or upload service is configured.
- Source files and OCR output remain under the local installation directory.
- This project does not provide authentication and must not be exposed directly
  to a LAN or the public internet.

## Upstream Relationship

The OCR engine, parser, and renderers come from MinerU and DocVortex. This
repository carries compatibility patches for those exact pinned versions. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) before redistributing.

## License

Project-specific code is licensed under Apache License 2.0. Patched upstream
components remain subject to their original licenses and additional terms. See
[LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Detailed Chinese usage instructions are in [使用说明.md](使用说明.md).
