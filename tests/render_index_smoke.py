"""Create the synthetic two-page PDF fixture used for layout regression."""

from __future__ import annotations

from pathlib import Path

from mineru.kit.gradio.artifacts import normalize_pdf_page_geometry
from mineru.render import PdfLayout, PdfRenderOptions, RenderFormat, render
from mineru.types import MiddleJson


def main() -> None:
    rows: list[str] = []
    for chapter in range(1, 5):
        rows.append(f"{chapter} 第{chapter}章标题……{chapter}")
        for section in range(1, 5):
            rows.append(f"{chapter}.{section} 二级标题……{chapter + section}")
            rows.append(f"{chapter}.{section}.1 三级标题……{chapter + section}")
    payload = {
        "schema": "docvortex.middle",
        "schema_version": "2.0",
        "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru", "version": "4.0.12"}},
        "extensions": {
            "docvortex_layout": {
                "version": 1,
                "pages": [
                    {"page_idx": 0, "width_pt": 1390.5, "height_pt": 2134.5},
                    {"page_idx": 1, "width_pt": 595.0, "height_pt": 842.0},
                ],
            }
        },
        "pages": [
            {
                "page_idx": 0,
                "blocks": [
                    {
                        "type": "index",
                        "index": 0,
                        "bbox": [0.041, 0.194, 0.93, 0.932],
                        "content": [
                            {"type": "text", "content": [{"type": "text", "content": row}]} for row in rows
                        ],
                    }
                ],
            },
            {
                "page_idx": 1,
                "blocks": [
                    {
                        "type": "text",
                        "index": 0,
                        "bbox": [0.1, 0.1, 0.9, 0.3],
                        "content": [{"type": "text", "content": "普通 A4 页面不缩放。"}],
                    }
                ],
            },
        ],
        "is_full_document": True,
    }
    document = MiddleJson.model_validate(payload)
    normalize_pdf_page_geometry(document)
    output = render(
        document,
        RenderFormat.PDF,
        options=PdfRenderOptions(document_title="Index layout smoke", layout=PdfLayout.ORIGINAL),
    )
    target = Path(__file__).with_name("v3-index-layout-smoke.pdf")
    target.write_bytes(bytes(output))
    print(target)


if __name__ == "__main__":
    main()
