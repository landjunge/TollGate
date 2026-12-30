"""Public links must retain the tested artifact identity and architecture."""
from pathlib import Path
import runpy
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
tool = runpy.run_path(str(ROOT / "scripts/update_installer_downloads.py"))


class Downloads(unittest.TestCase):
    def test_exact_package_only(self):
        for name, (slot, tag, build, digest) in tool["MAC_PACKAGES"].items():
            url = f"https://github.com/landjunge/TollGate/releases/download/{tag}/{name}"
            asset = dict(state="uploaded", size=1, name=name, digest=digest, browser_download_url=url)
            release = dict(tag_name=tag, published_at="2026-12-30", draft=False, assets=[asset])
            def select(**kwargs):
                return tool["select"]([{**release, **kwargs}], "TollGate")
            found = select()
            self.assertEqual(found, {slot: (tag, url)})
            html = tool["render"](found, "landjunge/TollGate", "main")
            self.assertEqual(html.count("PKG " + build), 2)
            self.assertIn('href="' + url + '"', html)
            svg = ElementTree.parse(ROOT / "assets/readme" / f"download-{slot}.svg")
            self.assertEqual(tool["mac_button"](slot, found),
                             (ROOT / "assets/readme" / f"download-{slot}.svg").read_text())
            self.assertNotIn("PKG", tool["mac_button"](slot, {}))
            label = dict(tool["SLOTS"])[slot]
            self.assertIn(label + " PKG " + build, svg.getroot().attrib["aria-label"])
            self.assertIn("PKG", "".join(svg.getroot().itertext()))
            for bad in (dict(size=0), dict(state="starter"), dict(digest="sha256:" + "0"*64),
                        dict(browser_download_url=url+"x"), dict(name=name+".disabled"),
                        dict(name="TollGate-bb1d7839-Intel.pkg"), dict(name="unverified-arm64.pkg"),
                        dict(name="TollGate.dmg")):
                self.assertEqual(select(assets=[{**asset, **bad}]), {})
            self.assertEqual(select(draft=True), {})
            self.assertEqual(select(tag_name="different"), {})


if __name__ == "__main__":
    unittest.main()
