# Local OCR Workbench for MinerU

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

## Requirements

- Windows 10 or 11 x64
- NVIDIA GPU with a recent driver for the selected PyTorch/CUDA build
- Git for applying upstream patches
- [uv](https://docs.astral.sh/uv/) 0.13.4 or a compatible release
- Network access for the first dependency and model download
- At least 15 GB free disk space

The pinned environment targets:

- Python 3.12.15
- MinerU 4.0.12
- DocVortex 0.5.16
- PyTorch 2.11.0+cu128
- RTX 2060 SUPER 8 GB has been tested with Standard models

## Install

```powershell
git clone <repository-url>
cd local-ocr-workbench
.\scripts\install.ps1
```

The installer:

1. Installs a project-local CPython 3.12.15 runtime.
2. Creates `.venv` and installs pinned dependencies.
3. Applies the MinerU and DocVortex patches.
4. Generates the local MinerU configuration.
5. Downloads and verifies Standard models.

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

## Repository Layout

```text
task-center/       Persistent FastAPI task center and frontend
scripts/           Install, patch, start, stop, and maintenance scripts
patches/           Reviewable patches against MinerU and DocVortex
assets/fonts/      Local CJK formula fallback and font license notice
config/            Configuration template
tests/             Dependency-light regression tests and synthetic PDF fixture
docs/              Architecture, testing, and troubleshooting notes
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
