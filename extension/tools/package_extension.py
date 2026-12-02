"""Build the zip to upload to the Chrome Web Store (the same extension everyone installs; maintainer mode stays
behind its switch on the settings page).

    python extension/tools/package_extension.py            # writes dist/cs221-lecture-linker-<version>.zip

Only runtime files go in: manifest.json, the top-level .js/.html/.css files, icons/*.png and data/panopto/*.json
(the mapping files: times and explanation notes). Left out: tests/, tools/, README.md and data/explanations/ (the
explanation pipeline's bundles, which hold caption quotes; the extension reads the notes from data/panopto/ instead).
Fails if a file the manifest or the code loads would be missing from the zip.
"""
import argparse
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXTENSION = os.path.dirname(HERE)
ROOT = os.path.dirname(EXTENSION)


def runtime_files(extension=EXTENSION):
    out = []
    for name in sorted(os.listdir(extension)):
        if os.path.isfile(os.path.join(extension, name)) and (name == "manifest.json" or name.endswith((".js", ".html", ".css"))):
            out.append(name)
    for folder, suffix in (("icons", ".png"), (os.path.join("data", "panopto"), ".json")):
        path = os.path.join(extension, folder)
        out += [f"{folder}/{n}".replace(os.sep, "/") for n in sorted(os.listdir(path)) if n.endswith(suffix)]
    return out


def referenced_files(extension=EXTENSION):
    """Files the manifest, importScripts, executeScript and the settings page's <script> tags load."""
    manifest = json.load(open(os.path.join(extension, "manifest.json")))
    refs = {manifest["background"]["service_worker"], manifest["options_page"], *manifest["icons"].values()}
    for script in manifest["content_scripts"]:
        refs.update(script.get("js", []) + script.get("css", []))
    for name in os.listdir(extension):
        if name.endswith((".js", ".html")):
            text = open(os.path.join(extension, name), encoding="utf-8").read()
            for call in re.findall(r"importScripts\(([^)]*)\)", text):
                refs.update(re.findall(r'"([^"]+\.js)"', call))
            refs.update(re.findall(r'files:\s*\["([^"]+)"\]', text))
            refs.update(re.findall(r'<script src="([^"]+)"', text))
    refs.add("data/panopto/index.json")
    return refs


def build(out_dir, extension=EXTENSION):
    files = runtime_files(extension)
    missing = sorted(referenced_files(extension) - set(files))
    if missing:
        raise SystemExit(f"Not in the package but loaded by the extension: {missing}")
    index = json.load(open(os.path.join(extension, "data", "panopto", "index.json")))
    absent = [n for n in index["lectures"] if f"data/panopto/{n}.json" not in files]
    if absent:
        raise SystemExit(f"Listed in data/panopto/index.json but missing: {absent}")
    version = json.load(open(os.path.join(extension, "manifest.json")))["version"]
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"cs221-lecture-linker-{version}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in files:
            z.write(os.path.join(extension, name), name)
    return path, files


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--out-dir", default=os.path.join(ROOT, "dist"))
    args = a.parse_args()
    path, files = build(args.out_dir)
    size = sum(os.path.getsize(os.path.join(EXTENSION, f)) for f in files)
    print(f"{path}: {len(files)} files, {size / 1e6:.1f} MB unpacked, {os.path.getsize(path) / 1e6:.1f} MB zipped")


if __name__ == "__main__":
    sys.exit(main())
