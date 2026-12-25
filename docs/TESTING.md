# Testing

## Static checks

```powershell
python -m compileall -q task-center scripts tests
node --check task-center/static/app.js
node --check task-center/static/pdf-viewer/viewer.mjs
```

## Patch checks

Apply the patches to a clean extraction of the pinned wheels:

```powershell
git apply --check --ignore-whitespace patches/mineru-4.0.12.patch
git apply --check --ignore-whitespace patches/docvortex-0.5.16.patch
```

Run these commands from a directory containing clean `mineru/` and
`docvortex/` package directories.

## Tests after installation

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

The integration tests are skipped automatically when MinerU dependencies are not
installed.

PDF layout regression coverage includes uniform small-page upscaling, body-font
normalization, directory indentation, and top-level formula line-break selection.
It also checks explicit newline preservation and rejects splits inside grouping
delimiters or unbalanced orphan line breaks.

Hardware-profile tests check the AMD dependency lock contains DirectML and no
CUDA/Torch/LMDeploy packages, and mock the DirectML-to-CPU session fallback.

## AMD RX 6800 verification

```powershell
.\scripts\install.ps1 -Hardware amd-windows
.\.venv\Scripts\python.exe -X utf8 scripts\verify_runtime.py --profile amd-windows
.\.venv\Scripts\python.exe -X utf8 scripts\hardware_probe.py --require-vendor amd --json
```

Confirm the ONNX providers are `DmlExecutionProvider, CPUExecutionProvider`,
the Vulkan probe finds the AMD GPU, and the active profile has no Torch or
LMDeploy distribution. Test Basic and Standard parsing on representative pages,
then force DirectML unavailable to verify the CPU fallback path. Run one
ten-page Standard job, record elapsed time, GPU usage, and logs, and repeat one
offline parse with local models.

To return to NVIDIA:

```powershell
.\scripts\stop.ps1
.\scripts\install.ps1 -Hardware nvidia-cuda
.\scripts\start.ps1
```

Models, tasks, and output must remain unchanged after the switch.

## Manual GPU verification

```powershell
.\.venv\Scripts\mineru-kit.exe models verify `
  --tier standard `
  --small-backend torch `
  --vlm-engine lmdeploy
```

Test with a document you are allowed to process. Do not commit user scans or
extracted textbook content.
