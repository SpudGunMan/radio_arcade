"""Self-contained Ragtime ZIP packaging tests (do not require Ragtime checkout)."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from scripts.build_ragtime_plugin import ROOT, output_archive, source_files


class PluginZipTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.ragtime = self.base / "ragtime"
        sdk = self.ragtime / "plugins" / "python" / "ragtime_plugin"
        sdk.mkdir(parents=True)
        (sdk / "__init__.py").write_text("__version__ = 'test'\n", encoding="utf-8")
        (sdk / "plugin.py").write_text("class Plugin: pass\n", encoding="utf-8")
        (sdk / "ui.py").write_text("def button(*a): pass\n", encoding="utf-8")
        (sdk / "__pycache__").mkdir()
        (sdk / "__pycache__" / "junk.pyc").write_bytes(b"not allowed")
        (self.ragtime / "LICENSE").write_text("MIT license test\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.ragtime), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.ragtime), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.ragtime), "-c", "user.name=Test",
                        "-c", "user.email=test@example.invalid", "commit", "-qm", "Fixture"],
                       check=True)

    def test_cross_platform_plugin_zips_and_reproducibility(self):
        for platform, expected in (("unix", ["python3", "main.py"]),
                                   ("windows", ["py", "-3", "main.py"])):
            first = self.base / (platform + "-1.zip")
            again = self.base / (platform + "-2.zip")
            output_archive(self.ragtime, first, platform)
            output_archive(self.ragtime, again, platform)
            self.assertEqual(first.read_bytes(), again.read_bytes())
            with zipfile.ZipFile(first) as zf:
                self.assertIsNone(zf.testzip())
                names = zf.namelist()
                self.assertEqual({name.split("/")[0] for name in names}, {"radio-arcade"})
                self.assertNotIn("radio-arcade/ragtime_plugin/__pycache__/junk.pyc", names)
                manifest = json.loads(zf.read("radio-arcade/plugin.json"))
                self.assertEqual(manifest["run"], expected)
                self.assertEqual((manifest["api"], manifest["app"], manifest["id"]),
                                 (1, 1, "radio-arcade"))
                self.assertIn("tabs", manifest["uses"])
                self.assertEqual(len(manifest["commit"]), 40)
                for member in ("radio-arcade/LICENSE", "radio-arcade/LICENSE-RAGTIME-SDK",
                               "radio-arcade/main.py",
                               "radio-arcade/ragtime_plugin/plugin.py",
                               "radio-arcade/radio_arcade/ragtime_tabs.py",
                               "radio-arcade/radio_arcade/web_assets/app.js"):
                    self.assertIn(member, names)

    def test_source_only_install_explains_how_to_recover(self):
        """Installing plugin.json alone must give an actionable error."""
        source = ROOT / "integrations" / "ragtime" / "main.py"
        bare = self.base / "incomplete-plugin"
        bare.mkdir()
        shutil.copyfile(source, bare / "main.py")
        command = [sys.executable, "-I", "-S", str(bare / "main.py")]
        result = subprocess.run(command, cwd=bare, text=True,
                                capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing ragtime_plugin/", result.stderr)
        self.assertIn("releases/latest", result.stderr)
        self.assertIn("NOT plugin.json", result.stderr)

        (bare / "ragtime_plugin").mkdir()
        (bare / "ragtime_plugin" / "__init__.py").write_text(
            "class Plugin: pass\n", encoding="utf-8")
        result = subprocess.run(command, cwd=bare, text=True,
                                capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing radio_arcade/", result.stderr)
        self.assertIn("releases/latest", result.stderr)

    def test_symlink_refused(self):
        src = self.base / "source"
        src.mkdir()
        (src / "safe.txt").write_text("OK", encoding="utf-8")
        (src / "linked.txt").symlink_to(src / "safe.txt")
        with self.assertRaisesRegex(ValueError, "symlink"):
            list(source_files(src))


if __name__ == "__main__":
    unittest.main()
