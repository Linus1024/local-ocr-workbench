"""Validate language switches and local links in project README files."""

from __future__ import annotations

from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit


REPO_ROOT = Path(__file__).resolve().parents[1]
_MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


class ReadmeTests(unittest.TestCase):
    def test_language_switches_are_bidirectional(self) -> None:
        english = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        chinese = (REPO_ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
        self.assertIn("[简体中文](README.zh-CN.md)", english)
        self.assertIn("[English](README.md)", chinese)
        self.assertNotIn("<repository-url>", english)
        self.assertNotIn("<仓库地址>", chinese)

    def test_local_readme_links_exist(self) -> None:
        for name in ("README.md", "README.zh-CN.md"):
            text = (REPO_ROOT / name).read_text(encoding="utf-8")
            for raw_target in _MARKDOWN_LINK_RE.findall(text):
                target = raw_target.strip().split(" ", 1)[0].strip("<>")
                parsed = urlsplit(target)
                if parsed.scheme or parsed.netloc or not parsed.path:
                    continue
                local_path = (REPO_ROOT / unquote(parsed.path)).resolve()
                self.assertTrue(local_path.exists(), f"{name}: missing local link target {target}")


if __name__ == "__main__":
    unittest.main()
