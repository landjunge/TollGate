"""Public links must retain the tested artifact identity and architecture."""
from pathlib import Path
import runpy
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
tool = runpy.run_path(str(ROOT / "scripts/update_installer_downloads.py"))


class Downloads(unittest.TestCase):
    def test_two_distinct_mac_downloads(self):
        packages = tool["MAC_PACKAGES"]
        self.assertEqual({p[0] for p in packages.values()}, {"macos-intel", "macos-apple-silicon"})
        assets = []
        tag = "preview-1.0.12-f577f173"
        for name, (_, pin, _, digest) in packages.items():
            if pin == tag:
                url = f"https://github.com/landjunge/TollGate/releases/download/{tag}/{name}"
                assets.append(dict(state="uploaded", size=1, name=name, digest=digest, browser_download_url=url))
        release = dict(tag_name=tag, published_at="2026-12-31", draft=False, assets=assets)
        found = tool["select"]([release], "TollGate")
        self.assertEqual(set(found), {"macos-intel", "macos-apple-silicon"})
        self.assertTrue(found["macos-intel"][1].endswith("-macos-intel.pkg"))
        self.assertTrue(found["macos-apple-silicon"][1].endswith("-macos-arm64.pkg"))
        for first, second in (assets, assets[::-1]):
            changed = [{**first, "digest": second["digest"]}, second]
            remaining = tool["select"]([{**release, "assets": changed}], "TollGate")
            slot = packages[second["name"]][0]
            self.assertEqual(remaining, {slot: found[slot]})

    def test_exact_package_only(self):
        for name, (slot, tag, build, digest) in tool["MAC_PACKAGES"].items():
            url = f"https://github.com/landjunge/TollGate/releases/download/{tag}/{name}"
            asset = dict(state="uploaded", size=1, name=name, digest=digest, browser_download_url=url)
            release = dict(tag_name=tag, published_at="2026-12-31", draft=False, assets=[asset])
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
