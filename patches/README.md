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
- Uniform document body typography with safe-area expansion for tight OCR boxes
- Explicit line-break preservation for multi-item OCR text blocks
- Formula safe-margin expansion, balanced reflow before scaling, and minimum-size diagnostics
- Uniform upscaling of unusually small pages to preserve readable body text
- OCR directory hierarchy recovery
- ONNX Runtime DirectML provider selection with per-model CPU fallback
- `MINERU_LLAMA_GPU_LAYERS` control for the llama.cpp Vulkan backend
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
