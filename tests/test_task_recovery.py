"""Test recovery of complete Gradio runs missing from the API job listing."""

from __future__ import annotations

import importlib.util
import json
import shutil
import unittest
import uuid
from pathlib import Path

for dependency in ("fastapi", "httpx", "mineru", "psutil", "uvicorn"):
    if importlib.util.find_spec(dependency) is None:
        raise unittest.SkipTest(f"{dependency} is required for task recovery tests")


class TaskRecoveryTests(unittest.TestCase):
    def test_orphan_run_is_recovered_once(self) -> None:
        app_path = Path(__file__).resolve().parents[1] / "task-center" / "app.py"
        spec = importlib.util.spec_from_file_location("mineru_task_center_app", app_path)
        assert spec is not None and spec.loader is not None
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)

        root = Path(__file__).resolve().parent / f".test-work-{uuid.uuid4().hex}"
        root.mkdir()
        try:
            app.DATA_DIR = root / "data"
            app.DB_PATH = app.DATA_DIR / "tasks.db"
            app.SOURCE_ROOT = app.DATA_DIR / "sources"
            app.IMAGE_UPLOAD_ROOT = app.DATA_DIR / "image-uploads"
            app.OUTPUT_ROOT = root / "output"
            app.init_db()

            run_root = app.OUTPUT_ROOT / "gradio" / "book_abcdef123456"
            run_root.mkdir(parents=True)
            (run_root / "source.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
            (run_root / "markdown.md").write_text("# Book\n", encoding="utf-8")
            (run_root / "structured_content.json").write_text("{}", encoding="utf-8")
            middle = {"pages": [{"page_idx": 0}, {"page_idx": 2}]}
            (run_root / "middle_json.json").write_text(json.dumps(middle), encoding="utf-8")

            self.assertEqual(app.recover_orphaned_gradio_runs(), 1)
            self.assertEqual(app.recover_orphaned_gradio_runs(), 0)
            with app.connect() as database:
                row = database.execute("SELECT page_range, source_path, output_dir FROM tasks").fetchone()
            self.assertEqual(row["page_range"], "1,3")
            self.assertTrue(Path(row["source_path"]).is_file())
            self.assertEqual(Path(row["output_dir"]), run_root)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
