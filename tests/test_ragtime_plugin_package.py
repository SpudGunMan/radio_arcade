"""Source-checkout and ZIP installation for Jeff's Ragtime plugin API."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from scripts.build_ragtime_plugin import ROOT, PLUGIN, output_archive, source_files, _assert_mirror
from scripts.sync_ragtime_plugin import compare_folder, sync_folder


# Execute in a separate interpreter from exactly the installed directory,
# independent of the Radio Arcade checkout and any project-specific PYTHONPATH.
SMOKE = """
import sys, tempfile
sys.path.insert(0, sys.argv[1])
from ragtime_plugin import FakeRagtime, Plugin
from radio_arcade.ragtime_integration import RagtimeArcade
with tempfile.TemporaryDirectory() as root:
    assert hasattr(Plugin, 'on_notice_opened')
    assert hasattr(FakeRagtime, 'open_notice')
    # The packaged copy must be 1.9.0+, not merely a compatible host.
    from ragtime_plugin import __version__ as sdk_version, globus
    assert tuple(map(int,sdk_version.split('.')[:2])) >= (1,8), sdk_version
    assert hasattr(Plugin, 'globus_layer') and hasattr(FakeRagtime, 'globus_click')
    p = Plugin(app=1, name='Radio Arcade', version='0.3.0', max_data=240)
    f = FakeRagtime(call='AG7SU', app=1)
    b = RagtimeArcade(p, data_dir=root, enable_web=False)
    f.attach(p)
    f.pump()
    assert p.has_globus, 'Host hello must enable Globus on SDK 1.8+'
    assert 'arcade' in f.tabs, f.tabs
    assert not f.sent
    assert not f.errors, f.errors
    print('PASS: isolated Ragtime handshake, native tab, and no RF')
    p.stop()
    f.pump()
    # Windows won't remove the temporary fixture while the rotating opaque
    # logger still owns an open file. The child has finished testing it.
    import logging
    logging.shutdown()
"""


class PluginSourceAndZipTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def smoke(self, plugin_folder: Path):
        p = subprocess.run([sys.executable, "-I", "-c", SMOKE, str(plugin_folder)],
                           cwd=plugin_folder, text=True, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("PASS: isolated Ragtime handshake", p.stdout)

    def test_source_folder_is_self_contained_and_synced(self):
        manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "0.3.3")
        self.assertEqual(manifest["id"], "radio-arcade")
        self.assertFalse(any(compare_folder(ROOT / "radio_arcade", PLUGIN / "radio_arcade")))
        self.assertEqual((PLUGIN / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
        self.assertIn(b"MIT License", (PLUGIN / "LICENSE-RAGTIME-SDK").read_bytes())
        self.assertTrue((PLUGIN / "ragtime_plugin" / "__init__.py").is_file())
        self.assertTrue((PLUGIN / "ragtime_plugin" / "globus.py").is_file())
        self.assertIn('"1.9.0"', (PLUGIN / "ragtime_plugin" / "__init__.py").read_text())
        self.smoke(PLUGIN)

    def test_source_install_cli_and_reinstallation(self):
        """Ragtime's source-folder-copy semantics also work via optional CLI."""
        root = self.base / "plugins"
        command = [sys.executable, str(PLUGIN / "install.py"), "--to", str(root)]
        for i in range(2):
            p = subprocess.run(command, text=True, capture_output=True, timeout=25)
            self.assertEqual(p.returncode, 0, p.stderr)
            folder = root / "radio-arcade"
            self.assertTrue((folder / "main.py").is_file())
            self.assertTrue((folder / "ragtime_plugin" / "__init__.py").is_file())
            self.assertTrue((folder / "radio_arcade" / "ragtime_tabs.py").is_file())
            installed = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(installed["run"], [sys.executable, "main.py"])
            self.assertEqual(installed["version"], "0.3.3")
            self.smoke(folder)
            if i == 0:
                (folder / "obsolete.txt").write_text("should be replaced", encoding="utf-8")
            else:
                self.assertFalse((folder / "obsolete.txt").exists())

    def test_cross_platform_plugin_zips_and_reproducibility(self):
        for platform, expected in (("unix", ["python3", "main.py"]),
                                   ("windows", ["py", "-3", "main.py"])):
            first = self.base / (platform + "-1.zip")
            again = self.base / (platform + "-2.zip")
            output_archive(first, platform)
            output_archive(again, platform)
            self.assertEqual(first.read_bytes(), again.read_bytes())
            with zipfile.ZipFile(first) as zf:
                self.assertIsNone(zf.testzip())
                names = zf.namelist()
                self.assertEqual({name.split("/")[0] for name in names}, {"radio-arcade"})
                self.assertFalse(any("__pycache__" in name or name.endswith(".pyc") for name in names))
                manifest = json.loads(zf.read("radio-arcade/plugin.json"))
                self.assertEqual(manifest["run"], expected)
                self.assertEqual((manifest["api"], manifest["app"], manifest["id"]),
                                 (1, 1, "radio-arcade"))
                self.assertEqual(manifest["version"], "0.3.3")
                self.assertIn("tabs", manifest["uses"])
                self.assertIn("globus", manifest["uses"])
                self.assertIn(b'__version__ = "1.9.0"', zf.read("radio-arcade/ragtime_plugin/__init__.py"))
                self.assertEqual(len(manifest["commit"]), 40)
                for member in ("radio-arcade/LICENSE", "radio-arcade/LICENSE-RAGTIME-SDK",
                               "radio-arcade/main.py",
                               "radio-arcade/ragtime_plugin/plugin.py",
                               "radio-arcade/ragtime_plugin/globus.py",
                               "radio-arcade/radio_arcade/world_globus.py",
                               "radio-arcade/radio_arcade/geo_challenge_ragtime.py",
                               "radio-arcade/radio_arcade/ragtime_tabs.py",
                               "radio-arcade/radio_arcade/web_assets/app.js"):
                    self.assertIn(member, names)
                with tempfile.TemporaryDirectory() as staging:
                    zf.extractall(staging)
                    self.smoke(Path(staging) / "radio-arcade")

    def test_incomplete_install_explains_source_and_zip_recovery(self):
        """Old installations without the copied packages have actionable errors."""
        source = PLUGIN / "main.py"
        bare = self.base / "incomplete-plugin"
        bare.mkdir()
        shutil.copyfile(source, bare / "main.py")
        command = [sys.executable, "-I", "-S", str(bare / "main.py")]
        result = subprocess.run(command, cwd=bare, text=True,
                                capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing ragtime_plugin/", result.stderr)
        self.assertIn("releases/latest", result.stderr)
        self.assertIn("integrations/ragtime/plugin.json", result.stderr)

        (bare / "ragtime_plugin").mkdir()
        (bare / "ragtime_plugin" / "__init__.py").write_text(
            "class Plugin: pass\n", encoding="utf-8")
        result = subprocess.run(command, cwd=bare, text=True,
                                capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing radio_arcade/", result.stderr)
        self.assertIn("releases/latest", result.stderr)

    def test_sync_detects_stale_or_extra_files(self):
        src, dst = self.base / "canonical", self.base / "mirrored"
        src.mkdir()
        dst.mkdir()
        (src / "wanted.py").write_text("latest", encoding="utf-8")
        (dst / "wanted.py").write_text("old", encoding="utf-8")
        (dst / "unused.py").write_text("obsolete", encoding="utf-8")
        missing, changed, extra = compare_folder(src, dst)
        self.assertEqual((missing, changed, extra), ([], ["wanted.py"], ["unused.py"]))
        with self.assertRaisesRegex(ValueError, "out of sync"):
            sync_folder(src, dst, check=True)
        sync_folder(src, dst, check=False)
        sync_folder(src, dst, check=True)
        _assert_mirror(src, dst, "fixture")

    def test_symlink_refused(self):
        src = self.base / "source"
        src.mkdir()
        (src / "safe.txt").write_text("OK", encoding="utf-8")
        (src / "linked.txt").symlink_to(src / "safe.txt")
        with self.assertRaisesRegex(ValueError, "symlink"):
            list(source_files(src))


if __name__ == "__main__":
    unittest.main()
