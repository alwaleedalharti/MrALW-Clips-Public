"""Distribution checks run without installing the application."""
import ast
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'windows'))
import distribution as build


class DistributionChecks(unittest.TestCase):
    def test_generated_versions_and_resource(self):
        self.assertEqual(build.numeric_version("1.2.3"), (1, 2, 3, 0))
        self.assertEqual(build.numeric_version("1.2.3.4"), (1, 2, 3, 4))
        source = build.version_resource(build.settings.VERSION)
        ast.parse(source, mode="eval")
        self.assertIn(repr(build.settings.VERSION), source)
        self.assertIn("MrALWClip.exe", source)
        self.assertIn("MrALW Clip", source)

    def test_invalid_file_version_is_rejected(self):
        for v in ["3", "0.0.0.65536", "0.0.0-dev", "1.2.3.4.5", "1.2.3\n"]:
            with self.assertRaises(ValueError):
                build.version_resource(v)

    def test_locked_direct_dependencies_and_pyinstaller(self):
        packages = [name.lower().replace("_", "-") for name, _ in build.locked_packages()]
        self.assertEqual(len(packages), len(set(packages)))
        self.assertTrue({"pyside6-essentials", "qrcode", "pillow", "cryptography",
                         "pyinstaller", "shiboken6"}.issubset(packages))

    def test_install_comparison_ignores_personal_files_but_rejects_changes(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / "bundle.zip"
            app = root / "MrALWClip"
            (app / "_internal").mkdir(parents=True)
            with zipfile.ZipFile(archive, "w") as z:
                for name in ["MrALWClip.exe", "Start-Diagnostic.cmd", "_internal/dependency.dll"]:
                    (app / name).write_bytes(b"fixture")
                    z.write(app / name, "MrALWClip/" + name)
            (app / "notes.txt").write_text("personal")
            self.assertEqual(build.verify_payload(archive, app), 3)
            (app / "MrALWClip.exe").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                build.verify_payload(archive, app)

    def test_incomplete_bundle_rejected(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "empty.zip"
            with zipfile.ZipFile(path, "w"):
                pass
            with self.assertRaises(ValueError):
                build.verify_payload(path, Path(folder))
