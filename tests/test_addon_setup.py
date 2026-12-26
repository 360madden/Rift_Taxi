"""Exercise one local add-on installation in disposable Documents folders.

The tests deliberately use spaces and a separate sibling folder. They
must never discover a game client, reload the UI or touch real user files.
"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rift_taxi.ia import installation, launcher
from test_console import invoke


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.target = self.base/"My Games"/"Interface"/"AddOns"/"RiftTaxi"
        self.target.parent.mkdir(parents=True)
        self.sibling = self.target.with_name("SomethingElse")
        self.sibling.mkdir()
        (self.sibling/"panel.lua").write_bytes(b"mine")
        for module, method, value in (
            (installation, "addon_directory", self.target),
            (installation, "run_directory", self.base/"private"/"ia-runs"),
        ):
            item = patch.object(module, method, return_value=value)
            item.start()
            self.addCleanup(item.stop)
        no_launch = patch.object(launcher, "new_session", side_effect=AssertionError("game launch"))
        no_launch.start()
        self.addCleanup(no_launch.stop)
        self.expected = {f.name: f.read_bytes() for f in installation.source_files()}

    def tearDown(self):
        self.assertEqual(self.snapshot(self.sibling), {"panel.lua": b"mine"})

    @staticmethod
    def snapshot(folder):
        return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}

    def install(self, *options, code=0):
        result, out, err = invoke("install-addon", *options, "--json")
        self.assertEqual((result, err), (code, ""), out)
        return json.loads(out)

    def test_missing_folder_install_and_idempotent_repeat(self):
        self.assertIn("install-addon", invoke("status")[1])
        self.assertFalse(self.target.exists())
        self.assertEqual(invoke("help", "install-addon")[0], 0)
        self.assertFalse(self.target.exists())
        data = self.install()
        self.assertEqual(data["state"], "installed")
        self.assertIsNone(data["backup"])
        self.assertEqual(self.snapshot(self.target), self.expected)
        self.assertFalse((self.base/"private").exists())
        mtimes = {f: f.stat().st_mtime_ns for f in self.target.iterdir()}
        self.assertEqual(self.install("--addon", str(self.target))["state"], "matched")
        self.assertEqual(mtimes, {f: f.stat().st_mtime_ns for f in self.target.iterdir()})

    def test_update_requires_an_exact_switch_and_preserves_an_external_backup(self):
        self.install()
        (self.target/"keep.txt").write_bytes(b"leave me")
        (self.target/"panel.lua").write_bytes(b"older version")
        (self.target/"utility.lua").unlink()
        before = self.snapshot(self.target)
        for flags in ((), ("--up",)):
            self.install(*flags, code=2)
            self.assertEqual(self.snapshot(self.target), before)
        report = self.install("--update")
        self.assertEqual(report["state"], "updated")
        backup = Path(report["backup"])
        self.assertTrue(backup.is_relative_to(self.base/"private"))
        self.assertEqual(self.snapshot(backup), {k: v for k, v in before.items() if k in self.expected})
        self.assertEqual(self.snapshot(self.target), {**self.expected, "keep.txt": b"leave me"})
        self.assertEqual(self.install("--update")["state"], "matched")

    def test_install_never_writes_siblings_unrelated_manifests_or_invalid_paths(self):
        for target in (self.sibling, self.base/"RiftTaxi", self.target.parent, self.target/".."):
            self.install("--addon", str(target), "--update", code=2)
        self.assertFalse(self.target.exists())
        self.target.mkdir()
        (self.target/"RiftAddon.toc").write_bytes(b'Identifier = "Other"')
        self.install("--update", code=2)
        self.assertEqual(self.snapshot(self.target), {"RiftAddon.toc": b'Identifier = "Other"'})

    def test_a_failed_write_restores_the_prior_installation_and_keeps_its_backup(self):
        self.install()
        from rift_taxi.ia import installer
        (self.target/"actions.lua").write_bytes(b"old actions")
        (self.target/"panel.lua").write_bytes(b"old panel")
        before = self.snapshot(self.target)
        publish = installer.publish
        calls = []
        def fail_second(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise OSError("simulated disk failure")
            return publish(*args, **kwargs)
        with patch.object(installer, "publish", side_effect=fail_second):
            report = self.install("--update", code=2)
        self.assertIn("restored", report["error"])
        self.assertEqual(self.snapshot(self.target), before)
        self.assertEqual(len(list((self.base/"private").rglob("panel.lua"))), 1)

    def test_failed_fresh_install_leaves_no_manifest_or_partial_directory(self):
        from rift_taxi.ia import installer
        original = installer.publish
        def fail_manifest(path, *args, **kwargs):
            if path.name == "RiftAddon.toc":
                raise OSError("out of space")
            return original(path, *args, **kwargs)
        with patch.object(installer, "publish", side_effect=fail_manifest):
            self.install(code=2)
        self.assertFalse(self.target.exists())

    def test_duplicate_identifier_or_backup_failure_cannot_replace_any_file(self):
        self.install()
        from rift_taxi.ia import installer
        toc = self.target/"RiftAddon.toc"
        toc.write_bytes(self.expected[toc.name]+b'\nIdentifier = "Other"\n')
        before = self.snapshot(self.target)
        self.install("--update", code=2)
        self.assertEqual(self.snapshot(self.target), before)
        toc.write_bytes(self.expected[toc.name])
        (self.target/"panel.lua").write_bytes(b"local edits")
        before = self.snapshot(self.target)
        with patch.object(installer, "_backup", side_effect=OSError("backup denied")):
            self.install("--update", code=2)
        self.assertEqual(self.snapshot(self.target), before)

    def test_status_distinguishes_existing_and_bundled_versions(self):
        self.install()
        toc = self.target/"RiftAddon.toc"
        toc.write_bytes(b'Identifier = "RiftTaxi"\nVersion = "0.4.0"')
        text = invoke("status")[1]
        self.assertIn("0.4.0", text)
        self.assertIn(installation.version(), text)
        data = json.loads(invoke("status", "--json")[1])["addon"]
        self.assertEqual(data["installedVersion"], "0.4.0")
        self.assertEqual(data["version"], installation.version())

    def test_linked_file_is_never_followed_even_with_update(self):
        self.install()
        panel = self.target/"panel.lua"
        panel.unlink()
        try:
            panel.symlink_to(self.sibling/"panel.lua")
        except (OSError, NotImplementedError):
            # A non-file object must be rejected on locked-down Windows too.
            panel.mkdir()
        self.install("--update", code=2)
        self.assertTrue(panel.is_symlink() or panel.is_dir())
