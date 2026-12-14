"""Offline checks for local documentation links and bilingual examples."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Docs(unittest.TestCase):
    def test_links(self):
        for doc in list(ROOT.glob("*.md")) + list((ROOT / "docs").glob("*.md")):
            text = doc.read_text(encoding="utf-8")
            self.assertFalse(re.search(r"\b\d\d:\d\d:\d\d\b", text))
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if link.startswith("https://"):
                    continue
                name, _, fragment = link.partition("#")
                target = doc.parent / name
                self.assertTrue(target.is_file(), link)
                if fragment:
                    headings = re.findall(r"^## (.+)$", target.read_text(encoding="utf-8"), re.M)
                    self.assertIn(fragment, [h.lower().replace(" ", "-") for h in headings])

    def test_translations(self):
        for name in ("README", "docs/networking", "SECURITY", "CONTRIBUTING", "CHANGELOG"):
            en, zh = [(ROOT / (name + suffix)).read_text(encoding="utf-8")
                      for suffix in (".md", ".zh-CN.md")]
            self.assertEqual(en.count("\n## "), zh.count("\n## "))
            self.assertEqual(en.count(" --> "), zh.count(" --> "))
            fences = chr(96) * 3
            commands = fences + "powershell(.*?)" + fences
            self.assertEqual(re.findall(commands, en, re.S), re.findall(commands, zh, re.S))
