# Upstream Patches

These patches are generated against the exact wheels pinned below:

- `mineru==4.0.12`
- `docvortex==0.5.16`

Apply them from `.venv\Lib\site-packages`:

```powershell
.\scripts\apply-patches.ps1
```

The patch set covers:

- Native Gradio run restoration and layout preview fixes
- PDF layout preservation and page-aspect-ratio handling
- OCR directory hierarchy recovery
- CJK text in formula rendering
- Large-result recovery-page fallback

Regenerate patches after changing site-package code:

```powershell
uv pip install --target <clean-dir> --no-deps mineru==4.0.12 docvortex==0.5.16
python scripts/generate_patches.py `
  --upstream <clean-wheel-extraction-layout> `
  --patched-site-packages .venv\Lib\site-packages `
  --output patches
```
