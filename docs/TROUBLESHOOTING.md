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
