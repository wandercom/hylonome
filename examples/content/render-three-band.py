"""Create an offline three-design example from the shipped synthetic library.

Run from a clean Hylonome source release using an installed kinbase-design.
This script never reads a user's configured library or private workspace.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def create_editorial(library):
    from kinbase_design.ingest.documents import read_document, write_document
    from kinbase_design.ingest.provenance import revised_shared
    from kinbase_design.language import validate
    from kinbase_design.language.revisions import changed_document
    from kinbase_design.language.versions import digest
    from kinbase_design.storage import inside, load_language, save_language

    source = library / "languages" / "lantern"
    target = library / "languages" / "editorial"
    parent = load_language(library, source.name)
    parent_version = digest(parent)
    method = f"Forked from {source.name}@{parent_version} with lighter paper"
    doc = changed_document(parent, {"/style/color/paper/$value": "#fefefe"})
    doc["id"] = target.name
    doc["name"] = "Editorial Example"
    doc["provenance"] = {"kind": "chosen", "method": method}

    # Copy only asset files so the first save has no predecessor.
    target.mkdir()
    assets = source / "assets"
    if assets.is_dir():
        shutil.copytree(assets, target / "assets")
    if not validate(library, target.name, doc)["accepted"]:
        raise ValueError("Editorial Example did not validate")

    # save_language inherits evidence only on edits. Start with the fork point's records.
    evidence = inside(source, "provenance", parent_version + ".json")
    prior = read_document(evidence) if evidence.is_file() else {}
    provenance = revised_shared(parent, doc, prior, "editorial-example-lighter-paper")
    saved = save_language(library, target.name, doc, reason=method)
    write_document(inside(target, "provenance", saved["version"] + ".json"), provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True,
                        help="new private scratch directory (must not exist)")
    args = parser.parse_args()
    cli = shutil.which("kinbase-design")
    if cli is None:
        parser.error("activate the environment with kinbase-design installed")
    root = args.out.absolute()
    root.mkdir(mode=0o700)
    library = root / "library"
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700)
    # Copy only the two example languages and the vocabulary they declare.
    shipped = ROOT / "library"
    for language in ("harbor", "lantern"):
        shutil.copytree(shipped / "languages" / language, library / "languages" / language)
    shutil.copytree(shipped / "vocabulary" / "v7", library / "vocabulary" / "v7")
    shutil.copy2(shipped / "FONT-LICENSE.txt", library / "FONT-LICENSE.txt")
    create_editorial(library)
    env = {key: value for key, value in os.environ.items()
           if key not in ("KINBASE_DESIGN_LIBRARY", "KINBASE_DESIGN_WORKSPACE", "KINBASE_DESIGN_LLM_COMMAND", "PYTHONPATH")}
    out = root / "page"
    receipt = subprocess.run([cli, "--library", str(library), "--workspace", str(workspace),
                    "render-adaptive", "--band", "0:harbor", "--band", "768:lantern",
                    "--band", "1440:editorial", "--content", str(ROOT / "examples/content/collection.json"),
                    "--out", str(out)], check=True, env=env, cwd=root, capture_output=True, text=True)
    if not json.loads(receipt.stdout).get("validated"):
        raise ValueError("adaptive export did not validate")
    manifest = json.loads((out / "adaptive.json").read_text())
    all_files = {str(path.relative_to(out)) for path in out.rglob("*") if path.is_file()}
    if all_files != set(manifest["files"]) | {"adaptive.json"}:
        raise ValueError("manifest does not match exported files")
    if not all(hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
               for name, digest in manifest["files"].items()):
        raise ValueError("bundle resource digest mismatch")
    if len({manifest["files"][slot + "/language.css"] for slot in manifest["languages"]}) != 3:
        raise ValueError("expected three distinct stylesheets")
    if stat.S_IMODE(out.stat().st_mode) != 0o700:
        raise ValueError("exported directory is not private")
    print("Open:", out / "index.html")
    print("Three distinct styles; verified", len(manifest["files"]),
          "resource digests. Actual viewport visual acceptance is unchecked.")


if __name__ == "__main__":
    main()
