"""Regression tests for source-ratio PDF geometry and directory indentation."""

from __future__ import annotations

import importlib.util
from io import BytesIO
import tempfile
import unittest
from pathlib import Path

if importlib.util.find_spec("mineru") is None:
    raise unittest.SkipTest("MinerU and DocVortex must be installed for this integration test")

from docvortex.render._internal.pdf.original import _infer_index_level
from docvortex.render._internal.pdf.original import OriginalPdfRenderer
from docvortex.render._internal.pdf.renderer import _PdfCanvas
from docvortex.render._internal.pdf.formula import DisplayFormulaFlowable, FormulaRenderer, split_formula_latex
from mineru.kit.gradio.artifacts import normalize_pdf_page_geometry
from mineru.types import MiddleJson
from mineru.render import PdfLayout, PdfRenderOptions, RenderFormat, render


class IndexLayoutTests(unittest.TestCase):
    def test_directory_levels(self) -> None:
        self.assertEqual(
            _infer_index_level("第一章 函数", previous_level=0, section_open=False, nested_depth=0),
            (0, False),
        )
        self.assertEqual(
            _infer_index_level("§ 1 实数", previous_level=0, section_open=False, nested_depth=0),
            (1, True),
        )
        self.assertEqual(
            _infer_index_level("1. 有理数", previous_level=1, section_open=True, nested_depth=0),
            (2, True),
        )
        self.assertEqual(
            _infer_index_level("1.2.1 设计特性", previous_level=1, section_open=False, nested_depth=0),
            (2, False),
        )

    def test_page_geometry_normalizes_without_changing_aspect_ratio(self) -> None:
        payload = {
            "schema": "docvortex.middle",
            "schema_version": "2.0",
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru", "version": "4.0.12"}},
            "extensions": {
                "docvortex_layout": {
                    "version": 1,
                    "pages": [
                        {"page_idx": 0, "width_pt": 595.0, "height_pt": 842.0},
                        {"page_idx": 1, "width_pt": 1390.5, "height_pt": 2134.5},
                        {"page_idx": 2, "width_pt": 288.0, "height_pt": 432.0},
                    ],
                }
            },
            "pages": [
                {"page_idx": 0, "blocks": []},
                {"page_idx": 1, "blocks": []},
                {"page_idx": 2, "blocks": []},
            ],
            "is_full_document": True,
        }
        document = MiddleJson.model_validate(payload)
        normalize_pdf_page_geometry(document)
        pages = document.extensions["docvortex_layout"]["pages"]
        self.assertEqual((pages[0]["width_pt"], pages[0]["height_pt"]), (595.0, 842.0))
        self.assertAlmostEqual(pages[1]["width_pt"] / pages[1]["height_pt"], 1390.5 / 2134.5, places=7)
        self.assertGreaterEqual(min(pages[2]["width_pt"], pages[2]["height_pt"]), 420.0)
        self.assertAlmostEqual(pages[2]["width_pt"] / pages[2]["height_pt"], 288.0 / 432.0, places=7)

    def test_formula_split_only_uses_top_level_relations(self) -> None:
        self.assertEqual(split_formula_latex(r"x+y=z"), [r"x+y=", "z"])
        self.assertEqual(split_formula_latex(r"\frac{a+b}{c}=x"), [r"\frac{a+b}{c}=", "x"])
        self.assertEqual(split_formula_latex(r"x\in A"), [r"x\in A"])

    def test_formula_does_not_split_inside_parentheses_or_leave_an_orphan_lhs(self) -> None:
        formula = r"g(x)=\ln(x+\sqrt{x^{2}+a^{2}})"
        self.assertEqual(split_formula_latex(formula, prefer_relations=False), [formula])

        renderer = FormulaRenderer()
        vector = renderer.render(formula, inline=False, font_size=10.5)
        flowable = DisplayFormulaFlowable(vector, latex=formula)
        self.assertIsNone(flowable.with_line_breaks(renderer, max_parts=2))

    def test_original_layout_preserves_explicit_text_newlines(self) -> None:
        payload = {
            "schema": "docvortex.middle",
            "schema_version": "2.0",
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru", "version": "4.0.12"}},
            "extensions": {
                "docvortex_layout": {
                    "version": 1,
                    "pages": [{"page_idx": 0, "width_pt": 400.0, "height_pt": 500.0}],
                }
            },
            "pages": [
                {
                    "page_idx": 0,
                    "blocks": [
                        {
                            "type": "text",
                            "index": 0,
                            "bbox": [0.1, 0.1, 0.9, 0.3],
                            "content": [{"type": "text", "content": "first line\nsecond line"}],
                        }
                    ],
                }
            ],
            "is_full_document": True,
        }
        document = MiddleJson.model_validate(payload)
        renderer = OriginalPdfRenderer(
            document,
            asset_resolver=None,
            document_title="newline regression",
            page_sizes={0: (400.0, 500.0)},
        )
        flowable = renderer._block_flowables(document.pages[0].blocks[0], 0)[0]
        canvas = _PdfCanvas(BytesIO(), document_title="newline regression")
        flowable.wrapOn(canvas, 320.0, 1000.0)
        self.assertEqual(len(flowable.blPara.lines), 2)

    def test_missing_index_child_boxes_render(self) -> None:
        entries = [
            "1 初识C语言……1",
            "1.1 C语言的起源……1",
            "1.2.1 设计特性……1",
        ]
        payload = {
            "schema": "docvortex.middle",
            "schema_version": "2.0",
            "metadata": {"file_suffix": "pdf", "producer": {"name": "mineru", "version": "4.0.12"}},
            "extensions": {
                "docvortex_layout": {
                    "version": 1,
                    "pages": [{"page_idx": 0, "width_pt": 1390.5, "height_pt": 2134.5}],
                }
            },
            "pages": [
                {
                    "page_idx": 0,
                    "blocks": [
                        {
                            "type": "index",
                            "index": 0,
                            "bbox": [0.05, 0.1, 0.95, 0.9],
                            "content": [
                                {"type": "text", "content": [{"type": "text", "content": entry}]}
                                for entry in entries
                            ],
                        }
                    ],
                }
            ],
            "is_full_document": True,
        }
        document = MiddleJson.model_validate(payload)
        normalize_pdf_page_geometry(document)
        output = render(
            document,
            RenderFormat.PDF,
            options=PdfRenderOptions(document_title="index test", layout=PdfLayout.ORIGINAL),
        )
        self.assertGreater(len(output), 1000)


if __name__ == "__main__":
    unittest.main()
