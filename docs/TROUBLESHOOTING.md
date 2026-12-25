# Troubleshooting

## `uv trampoline failed to spawn Python child process`

The virtual environment launchers exist, but the base interpreter is missing.
Restore the project-local runtime:

```powershell
$env:UV_PYTHON_INSTALL_DIR = "$PWD\runtime\python"
uv python install 3.12.15 --no-registry
```

Then rerun `scripts\start.ps1`. The startup script discovers the installed
CPython 3.12 directory and repairs `.venv\pyvenv.cfg`.

## Models report missing

`mineru-kit models verify` needs the project environment:

```powershell
$env:MINERU_HOME = "$PWD\data\mineru-home"
$env:MINERU_CONFIG = "$env:MINERU_HOME\config.yaml"
$env:MINERU_MODEL_SOURCE = "local"
```

Running the command without these variables may inspect a different user-level
cache.

## Tasks are missing from the task center

Refresh the task center. The monitor recovers complete run directories under
`output\gradio`. If recovery still fails, confirm that all of these exist in the
run directory:

- `source.*`
- `middle_json.json`
- `markdown.md`
- `structured_content.json`

## The browser shows an empty result after completion

Completed artifacts remain in `output\gradio`. Open the task's **详情** entry, or
use:

```text
http://127.0.0.1:7860/?restore=<gradio_run_id>
```

Large results automatically fall back to this page if the live result payload is
not applied within three seconds.

## Hardware profile does not match the current GPU

The active profile is stored in `data\hardware-profile.json`. If the GPU was
replaced, stop the service and reinstall the matching profile:

```powershell
.\scripts\stop.ps1
.\scripts\install.ps1 -Hardware amd-windows
```

Use `-Hardware nvidia-cuda` to switch back. The installer stages a new `.venv`
and keeps the old environment if validation fails.

## AMD DirectML or Vulkan problems

- Verify the AMD Adrenalin driver exposes Vulkan:
  `.\.venv\Scripts\python.exe scripts\hardware_probe.py --require-vendor amd --json`
- Verify the runtime:
  `.\.venv\Scripts\python.exe scripts\verify_runtime.py --profile amd-windows`
- `DmlExecutionProvider` must be present for GPU small-model acceleration.
  If a model graph fails DirectML initialization, that model falls back to
  `CPUExecutionProvider` and logs a warning.
- Set `MINERU_LLAMA_GPU_LAYERS=0` to test CPU-only VLM execution and isolate
  Vulkan issues.
- Do not expose the loopback-only services after switching hardware; security
  behavior is unchanged.
