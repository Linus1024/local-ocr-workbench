# Architecture

## Components

### MinerU WebUI

The Gradio application comes from MinerU 4.0.12. The patch set adds:

- Persisted run restoration through `/?restore=<gradio_run_id>`
- Correct sizing for source PDF and Markdown previews
- Large-result fallback to a persisted restore page
- Source-ratio PDF normalization
- Directory hierarchy recovery

### Task center

`task-center/app.py` is a local FastAPI service. It:

- Polls the managed MinerU V1 API every two seconds.
- Persists task state in `data/task-center/tasks.db`.
- Recovers complete Gradio runs from `output/gradio` when the API job list is
  unavailable.
- Owns the browser UI for queue management and task metadata.
- Serves source files, Markdown, images, and generated exports.

### PDF patches

`patches/mineru-4.0.12.patch` and `patches/docvortex-0.5.16.patch` modify
installed wheels. They are intentionally pinned because they touch private
renderer and Gradio behaviors.

## Data Flow

```text
source document
    |
    v
MinerU managed API
    |
    +--> Gradio run directory under output/gradio
    |      source.*, origin.pdf, layout.pdf, middle_json.json,
    |      markdown.md, structured_content.json, images/, downloads/
    |
    +--> task center SQLite record
           status, page range, progress, source path, output path
    |
    v
browser: task list -> native Gradio restore page or task information page
```

The task center never owns the OCR model. It coordinates the local MinerU
service and persists the resulting artifacts.

## Layout Pipeline

1. MinerU provides normalized block bounding boxes and page geometry.
2. Source pages with an edge over 1200 pt are scaled uniformly.
3. Pages whose short edge is below 420 pt are upscaled uniformly so ordinary
   10.5 pt body styles do not collapse to unreadable 5–6 pt text.
4. Missing directory child boxes are inferred from numbering levels.
5. Ordinary body blocks share one document-level font size. Vertical OCR
   bounding boxes may borrow nearby safe whitespace before spacing is compacted.
6. Explicit line breaks inside OCR text blocks are preserved in original-layout
   mode so numbered questions, options, and property lists do not collapse.
7. Display formulas first try column, source-box, and page-margin safe areas,
   then balanced 2–4 row reflow outside grouping delimiters, then uniform
   scaling as the last resort.
8. PDF source documents are rendered with `PdfLayout.ORIGINAL`.
9. Semantic reflow is never selected silently.
