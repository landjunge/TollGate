#!/usr/bin/env python3
"""Refresh verified installer slots in both READMEs; keep source downloads separate."""
import json
import os
import re
import urllib.request
from html import escape
from pathlib import Path

START = "<!-- AUTO-DOWNLOADS:START -->"
END = "<!-- AUTO-DOWNLOADS:END -->"
SLOTS = [("macos-apple-silicon", "macOS Apple Silicon"), ("macos-intel", "macOS Intel"), ("windows", "Windows"), ("linux-desktop", "Linux Desktop"), ("debian-server", "Debian Server")]

# Add a tuple only after the anonymous download and target checks succeed.
# No architecture inference for a historical, unverified or renamed Mac asset.
MAC_PACKAGES = {
    "TollGate-1.0.12-1231.1-f577f173-macos-arm64.pkg": (
        "macos-apple-silicon", "preview-1.0.12-f577f173", "1.0.12.1231.1",
        "sha256:d1fc53be4b02caebf87b33f28946fc1406695321f5cad28c7410aea3c0ad4d94",
    ),
    "TollGate-1.0.12-1231.1-f577f173-macos-intel.pkg": (
        "macos-intel", "preview-1.0.12-f577f173", "1.0.12.1231.1",
        "sha256:c58935027b32864e68a11870e1d0c7796040681a129c83b57dcfedd1ab935cc7",
    ),
}


def verified_mac(release, asset):
    name = asset.get("name", "")
    if name not in MAC_PACKAGES:
        return False
    slot, tag, build, digest = MAC_PACKAGES[name]
    return (release.get("tag_name") == tag and asset.get("digest") == digest
            and asset.get("browser_download_url") ==
            f"https://github.com/landjunge/TollGate/releases/download/{tag}/{name}")


def classify(name, product):
    n = name.lower()
    if any(x in n for x in ("source", "checksum", "sha256", "debug", "symbols", "sbom", "manifest")):
        return []
    # A release ZIP qualifies only when named as a versioned product installer.
    product_prefix = re.escape(product.lower())
    if re.fullmatch(
        product_prefix + r"-v?[0-9]+(?:\.[0-9]+)+[a-z0-9.-]*"
        r"-windows-(?:x86_64|amd64|x64)-standalone\.zip",
        n,
    ):
        return ["windows"]
    if n.endswith(".pkg"):
        return [MAC_PACKAGES[name][0]] if name in MAC_PACKAGES else []
    if n.endswith((".exe", ".msi")) and re.search(r"(win|setup)", n):
        return ["windows"]
    if n.endswith((".appimage", ".deb", ".rpm")):
        return ["debian-server" if "server" in n else "linux-desktop"]
    return []

def select(releases, product):
    found = {}
    for release in sorted((r for r in releases if not r.get("draft") and r.get("published_at")), key=lambda r: r["published_at"], reverse=True):
        for asset in release.get("assets", []):
            if asset.get("state") != "uploaded" or not asset.get("size") or not asset.get("browser_download_url"):
                continue
            for key in classify(asset["name"], product):
                if key.startswith("macos-") and not verified_mac(release, asset):
                    continue
                found.setdefault(key, (release["tag_name"], asset["browser_download_url"]))
    return found

def render(found, repo, branch):
    items = []
    for key, label in SLOTS:
        path = "assets/readme/download-" + key + ".svg"
        if key in found:
            if key == "windows":
                path = "assets/readme/download-windows-available.svg"
            version, url = found[key]
            if key.startswith("macos-"):
                name = url.rsplit("/", 1)[-1]
                slot, tag, build, _ = MAC_PACKAGES[name]
                if key != slot or tag != version:
                    raise ValueError("Mismatched Mac package slot")
                label += " PKG " + build
            items.append('<a href="' + escape(url, quote=True) + '" title="' + escape(label + " " + version, quote=True) + '"><img src="' + path + '" alt="Download ' + escape(label) + '" width="190" height="52"></a>')
        else:
            state = "Nicht verfügbar / Unavailable" if key.startswith("macos-") else "In Vorbereitung / Coming soon"
            items.append('<img src="' + path + '" alt="' + escape(label) + ': ' + state + '" width="190" height="52">')
    source = "https://github.com/" + repo + "/archive/refs/heads/" + branch + ".zip"
    return '<p align="center">\n  ' + '\n  &nbsp;\n  '.join(items) + '\n</p>\n<p align="center"><a href="' + source + '">Quellcode herunterladen / Download source ZIP</a></p>'

def mac_button(key, found):
    label = dict(SLOTS)[key]
    if key not in found:
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="190" height="52" viewBox="0 0 190 52"><rect x="1" y="1" width="188" height="50" rx="10" fill="#555b64" stroke="#858b94"/><text x="95" y="23" text-anchor="middle" font-family="Arial" font-size="13" fill="white">{label}</text><text x="95" y="39" text-anchor="middle" font-family="Arial" font-size="10" fill="white">Nicht verfügbar / Unavailable</text></svg>\n'
    tag, url = found[key]
    slot, pin, version, _ = MAC_PACKAGES[url.rsplit("/", 1)[-1]]
    if slot != key or pin != tag or not re.fullmatch(r"[0-9]+(?:[.][0-9]+)+", version):
        raise ValueError("Invalid installer identity")
    build = ".".join(version.split(".")[-2:])
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="190" height="52" viewBox="0 0 190 52" role="img" aria-label="Download {label} PKG {version}"><title>Download {label} PKG {version}</title><rect x="1" y="1" width="188" height="50" rx="10" fill="#555b64" stroke="white" stroke-width="1.5"/><path d="M24 14v14m-6-6 6 6 6-6M17 34h14" fill="none" stroke="white" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><text x="110" y="23" text-anchor="middle" font-family="Arial,Helvetica,sans-serif" font-size="14" font-weight="700" fill="white">{label}</text><text x="110" y="39" text-anchor="middle" font-family="Arial,Helvetica,sans-serif" font-size="11" fill="white">PKG · {build} · Download</text></svg>\n'


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("SOURCE_BRANCH", "main")
    token = os.environ.get("GITHUB_TOKEN", "")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "installer-readme-refresh"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request("https://api.github.com/repos/" + repo + "/releases?per_page=100", headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        releases = json.load(response)
    found = select(releases, repo.rsplit("/", 1)[-1])
    block = render(found, repo, branch)
    for key in ("macos-intel", "macos-apple-silicon"):
        Path(f"assets/readme/download-{key}.svg").write_text(mac_button(key, found), encoding="utf-8")
    for page in (Path("README.md"), Path("README.de.md")):
        original = page.read_text(encoding="utf-8")
        if original.count(START) != 1 or original.count(END) != 1:
            raise SystemExit("Missing or duplicate download markers: " + str(page))
        head, tail = original.split(START, 1)
        remainder = tail.split(END, 1)[1]
        updated = head + START + "\n" + block + "\n" + END + remainder
        if updated != original:
            page.write_text(updated, encoding="utf-8")
    print("Updated download sections in both READMEs; verified asset metadata for", len(found), "platforms")

if __name__ == "__main__":
    main()
