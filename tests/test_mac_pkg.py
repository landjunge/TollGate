"""Synthetic tests of installed ownership, paths and executable bits. No build."""

import importlib.util
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET


SPEC = importlib.util.spec_from_file_location("mac_pkg", Path(__file__).resolve().parents[1] / "packaging_tools/mac_pkg.py")
pkg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pkg)


class Package(unittest.TestCase):
    def test_installed_modes(self):
        path = "./App.app/Contents/Resources/runtime/fastapi/__init__.py"
        expected = {"./App.app": ("40755", ""), path: ("100644", "")}
        good = ".\t40755\t0/0\n./App.app\t40755\t0/0\n" + path + "\t100644\t0/0"
        pkg.check_bom(good, expected)
        for bad in [good.replace("100644", m) for m in ("100600", "100711", "100666", "104755")] + [
            good.replace("40755", "40700"), good.replace("0/0", "501/20"),
            good.splitlines()[0], good + "\n" + good, good + "\n./User\t40755\t0/0",
        ]:
            with self.assertRaises(ValueError):
                pkg.check_bom(bad, expected)

    def test_copy_only(self):
        with tempfile.TemporaryDirectory() as work:
            app = Path(work) / "App.app"
            app.mkdir()
            file = app / "library.py"
            file.write_bytes(b"fixture")
            file.chmod(0o600)
            self.assertEqual(pkg.inventory(app)["./App.app/library.py"][0], "100644")
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            file.chmod(0o711)
            self.assertEqual(pkg.inventory(app)["./App.app/library.py"][0], "100755")
            (app / "link").symlink_to("..")
            with self.assertRaises(ValueError):
                pkg.inventory(app)

    def test_package_identity(self):
        xml = ('<pkg-info identifier="fixture" version="1" install-location="/Applications" relocatable="false">'
               '<bundle id="id" path="./App.app"/><upgrade-bundle><bundle id="id"/></upgrade-bundle>'
               '<strict-identifier><bundle id="id"/></strict-identifier></pkg-info>')
        args = ("fixture", "1", Path("App.app"), "id")
        pkg.check_info(ET.fromstring(xml), *args)
        for bad in (xml.replace("Applications", "tmp"), xml.replace("false", "true"),
                    xml.replace("</pkg-info>", "<scripts/></pkg-info>"), xml.replace("App.app", "Other.app")):
            with self.assertRaises(ValueError):
                pkg.check_info(ET.fromstring(bad), *args)
