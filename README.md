# Local OCR Workbench for MinerU

English | [简体中文](README.zh-CN.md)

> **Purpose:** turn MinerU from a powerful OCR engine into a usable, persistent, local Windows workbench for real documents—especially scanned textbooks, exercises, formulas, and multi-page PDFs.

## Why this project exists

MinerU provides the document parsing, OCR, formula/table recognition, and VLM capabilities. Running it as a daily local tool still requires a reliable task lifecycle, result recovery, side-by-side review, predictable PDF export, and hardware setup that does not depend on occasional one-off commands.

This project adds those pieces **around MinerU** without forking or replacing it. It pins MinerU 4.0.12 and DocVortex 0.5.16, applies reviewable upstream patches, and provides a local browser workbench. The repository contains **source code and patches only**—Python runtimes, model weights, user documents, databases, logs, and OCR output are never committed.

## What this project adds beyond MinerU

| Area | Upstream foundation | Added or modified by this project |
|---|---|---|
| OCR and document understanding | MinerU small models and MinerU VLM | NVIDIA/AMD hardware profiles, ONNX DirectML with CPU fallback, llama.cpp Vulkan configuration, staged installation and runtime verification |
| PDF rendering | DocVortex 0.5.16 | Original-layout patches for more consistent typography, formula-aware layout, index indentation, explicit OCR line breaks, and CJK formula fallback |
| Daily workflow | MinerU Gradio WebUI and local API | Persistent SQLite task center, queue management, cancellation/deletion, completed-run recovery, source/Markdown comparison, and image OCR viewer |
| Windows operation | Python and dependency tooling | Portable project-local Python runtime, offline local model source, loopback-only services, patch generation, logs, and hardware status reporting |

The OCR models and core document-understanding logic remain MinerU's work. The PDF engine remains DocVortex's work. This repository's value is the **integration layer, workflow, robustness fixes, and layout-preserving export enhancements**.

## Capabilities

- Local-only MinerU WebUI and API on `127.0.0.1`
- Persistent task center independent of browser lifetime
- Cancel/delete tasks and open source or result folders
- Restore the complete native Gradio result page from the task history
- Recover completed runs even when the API job list has been reset
- PDF.js source preview beside Markdown/JSON results
- Image OCR viewer with selectable text regions and a text sidebar
- Layout-preserving PDF export from OCR structure
- Source-page aspect-ratio preservation without forced A4 conversion
- Document-wide body typography with formula-aware spacing, safe-area expansion, and balanced line breaking
- Explicit OCR line-break preservation in original-layout text blocks
- Directory hierarchy recovery for OCR index blocks without child boxes
- Embedded CJK formula font fallback
- Hardware profiles for NVIDIA CUDA and AMD Windows (DirectML + Vulkan)

## Scope and expectations

- **Source repository:** the first installation downloads Python, dependencies, and models.
- **Local single-user tool:** services bind only to loopback and have no built-in authentication.
- **Not an official MinerU distribution:** MinerU and DocVortex retain their own licenses and notices.
- **Hardware behavior:** the NVIDIA CUDA/LMDeploy path is the faster tested path. The AMD Windows DirectML/Vulkan path is functional and tested on RX 6800, but llama.cpp VLM throughput is lower than CUDA/LMDeploy; prefer `Standard` for routine AMD work.

## Requirements

- Windows 10 or Windows 11 x64
- NVIDIA GPU with a recent driver, or an AMD Radeon GPU with Vulkan support
- Git for applying upstream patches
- [uv](https://docs.astral.sh/uv/) 0.13.4 or a compatible release
- Network access for the first dependency and model download
- At least 15 GB of free disk space

## Hardware profiles

| Profile | Small models | VLM | Requirements |
|---|---|---|---|
| `nvidia-cuda` | PyTorch CUDA | LMDeploy | NVIDIA driver, CUDA 12.8 build |
| `amd-windows` | ONNX Runtime DirectML | llama.cpp Vulkan | Vulkan-capable AMD driver; tested on RX 6800 |

Pinned runtime targets:

- Python 3.12.15
- MinerU 4.0.12
- DocVortex 0.5.16
- NVIDIA: PyTorch 2.11.0+cu128 and LMDeploy 0.17.0
- AMD: ONNX Runtime DirectML 1.24.4 and Vulkan-enabled `mineru-llama-cpp`

Only one hardware profile is active in `.venv` at a time. Switching profiles rebuilds `.venv` only after the candidate environment passes validation; model caches, task records, and OCR output are preserved.

## Quick start

```powershell
git clone https://github.com/Linus1024/local-ocr-workbench.git
cd local-ocr-workbench
.\scripts\install.ps1
```

If PowerShell blocks local scripts, run the installer without changing the machine-wide policy:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

`install.ps1` detects the active GPU by default. Select a profile explicitly when needed:

```powershell
.\scripts\install.ps1 -Hardware nvidia-cuda
.\scripts\install.ps1 -Hardware amd-windows
```

To install dependencies only:

```powershell
.\scripts\install.ps1 -SkipModels
```

The installer:

1. Installs a project-local CPython 3.12.15 runtime.
2. Selects the NVIDIA or AMD profile and creates a candidate `.venv`.
3. Applies the MinerU and DocVortex patches.
4. Verifies the ONNX/DirectML, CUDA, and Vulkan runtime requirements.
5. Atomically replaces `.venv`, writes the active profile, and generates the MinerU config.
6. Downloads and verifies the profile-specific Standard models.

## Run and stop

Double-click `启动 MinerU.cmd`, or run:

```powershell
.\scripts\start.ps1
```

Default endpoints:

- MinerU WebUI: `http://127.0.0.1:7860`
- Task center: `http://127.0.0.1:7871`

Stop both services with `停止 MinerU.cmd` or:

```powershell
.\scripts\stop.ps1
```

The task-center header shows the active backend, for example `AMD · DirectML + Vulkan` or `NVIDIA · CUDA + LMDeploy`. If DirectML or a specific ONNX model initialization fails, that session falls back to CPU and records a warning.

## Repository layout

```text
task-center/       Persistent FastAPI task center and browser frontend
scripts/           Install, patch, hardware probe, start, stop, and verification scripts
patches/           Reviewable patches against pinned MinerU and DocVortex versions
assets/fonts/      Local CJK formula fallback and font license notice
config/            Configuration templates and NVIDIA/AMD hardware profiles
requirements.*     Pinned NVIDIA and AMD dependency sets
tests/             Dependency-light regression tests and synthetic PDF fixture
docs/              Architecture, testing, and troubleshooting notes
CHANGELOG.md       Version history
```

## Privacy and security

- Both HTTP services bind only to loopback.
- No cloud OCR, remote LLM post-processing, or upload service is configured.
- Source files and OCR output remain under the local installation directory.
- This project does not provide authentication and must not be exposed directly to a LAN or the public internet.

## Upstream relationship and license

The OCR engine, parser, and renderer come from [MinerU](https://github.com/opendatalab/MinerU) and DocVortex. This repository carries compatibility patches for exact pinned versions. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) before redistributing.

Project-specific code is licensed under Apache License 2.0. Patched upstream components remain subject to their original licenses and additional terms. See [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Documentation

- [使用说明.md](使用说明.md) — detailed Chinese user guide
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — architecture and data flow
- [docs/TESTING.md](docs/TESTING.md) — regression and hardware verification
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — common failures
- [CHANGELOG.md](CHANGELOG.md) — release history
- [CONTRIBUTING.md](CONTRIBUTING.md) — contribution and patch rules
- [SECURITY.md](SECURITY.md) — local-only security boundary
