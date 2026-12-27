"""Standalone adaptive export checks: no browser, host, or real content."""
import hashlib
import json
import os
import pytest
import shutil
import stat

from tests.content_support import assert_portable, content_library, write_content


def test_adaptive_bundle_reuses_semantics_and_complete_local_styles(content_library, tmp_path):
    source, _ = write_content(tmp_path / "source")
    out = tmp_path / "adaptive"
    cli = content_library.json
    cli("render-page", "harbor", "--content", source, "--out", tmp_path / "h")
    cli("render-page", "lantern", "--content", source, "--out", tmp_path / "l")
    result = cli("render-adaptive", "--compact", "harbor", "--wide", "lantern",
                 "--wide-from", 768, "--content", source, "--out", out)
    assert result["validated"] is True and result["rendered_check"] == "unchecked"
    assert stat.S_IMODE(out.stat().st_mode) == 0o700
    assert (out / "index.html").read_bytes() == (tmp_path / "h/index.html").read_bytes()
    assert (out / "index.html").read_bytes() == (tmp_path / "l/index.html").read_bytes()
    assert (out / "language.css").read_text().split('\n',1)[1] == (
        '@import url("compact/language.css") (width < 768px);\n'
        '@import url("wide/language.css") (width >= 768px);\n')
    for name, original in (("compact", "h"), ("wide", "l")):
        assert (out / name / "language.css").read_bytes() == (tmp_path / original / "language.css").read_bytes()
        for path in (tmp_path / original / "assets").rglob("*"):
            if path.is_file():
                assert (out / name / "assets" / path.relative_to(tmp_path / original / "assets")).read_bytes() == path.read_bytes()
    manifest = json.loads((out / "adaptive.json").read_text())
    assert_portable(out)
    assert manifest["languages"]["compact"]["id"] == "harbor"
    assert manifest["languages"]["wide"]["id"] == "lantern"
    assert set(manifest["files"]) == {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()} - {"adaptive.json"}
    for path, expected in manifest["files"].items():
        assert hashlib.sha256((out / path).read_bytes()).hexdigest() == expected
    # Existing output is never rewritten, even when the command is repeated.
    original = (out / "adaptive.json").read_bytes()
    content_library.cli("render-adaptive", "--compact", "harbor", "--wide", "lantern",
                         "--wide-from", 768, "--content", source, "--out", out, code=2)
    assert (out / "adaptive.json").read_bytes() == original


def test_invalid_breakpoint_does_not_create_bundle(content_library, tmp_path):
    source, _ = write_content(tmp_path / "source")
    out = tmp_path / "bad"
    content_library.cli("render-adaptive", "--compact", "harbor", "--wide", "lantern",
                         "--wide-from", 100, "--content", source, "--out", out, code=2)
    assert not out.exists()


def test_three_band_private_output_and_archived_snapshots(content_library, tmp_path):
    source, _ = write_content(tmp_path / "source")
    third = content_library.path("editorial")
    shutil.copytree(content_library.path("lantern").parent, third.parent)
    doc = json.loads(third.read_text())
    doc["id"], doc["name"] = "editorial", "Editorial Example"
    doc["style"]["color"]["paper"]["$value"] = "#fefefe"
    third.write_text(json.dumps(doc))
    out = tmp_path / "private"
    out.mkdir(mode=0o700)
    result = content_library.json("render-adaptive", "--band", "0:harbor", "--band",
        "768:lantern", "--band", "1440:editorial", "--content", source, "--out", out)
    assert result["validated"]
    assert stat.S_IMODE(out.stat().st_mode) == 0o700
    assert '(768px <= width < 1440px)' in (out / "language.css").read_text()
    assert '(width >= 1440px)' in (out / "language.css").read_text()
    assert_portable(out)
    manifest = json.loads((out / "adaptive.json").read_text())
    assert manifest["builder"]["version"]
    for entry in manifest["languages"].values():
        assert (content_library.path(entry["id"]).parent / "versions" / (entry["version"] + ".json")).is_file()


def test_duplicate_language_and_existing_content_bundle_rejected(content_library, tmp_path):
    source, _ = write_content(tmp_path / "source")
    out = tmp_path / "existing"
    cli = content_library.cli
    cli("render-adaptive", "--compact", "harbor", "--wide", "harbor", "--wide-from",
        768, "--content", source, "--out", out, code=2)
    assert not out.exists()
    cli("render-page", "harbor", "--content", source, "--out", out)
    before = (out / "index.html").read_bytes()
    cli("render-adaptive", "--compact", "harbor", "--wide", "lantern", "--wide-from",
        768, "--content", source, "--out", out, code=2)
    assert (out / "index.html").read_bytes() == before

def test_group_shared_directory_refused_unchanged(content_library, tmp_path):
    source, _ = write_content(tmp_path / "source")
    out = tmp_path / "shared"
    out.mkdir()
    out.chmod(0o750)
    before = out.stat()
    content_library.cli("render-adaptive", "--compact", "harbor", "--wide", "lantern",
                        "--wide-from", 768, "--content", source, "--out", out, code=2)
    after = out.stat()
    assert (after.st_ino, after.st_uid, after.st_gid, after.st_mode) == (
        before.st_ino, before.st_uid, before.st_gid, before.st_mode)
    assert not list(out.iterdir())


def test_private_foreign_group_refused_when_user_has_second_group(content_library, tmp_path):
    source, _ = write_content(tmp_path / "source")
    out = tmp_path / "private"
    out.mkdir()
    out.chmod(0o700)
    initial = out.stat()
    groups = [g for g in os.getgroups() if g != initial.st_gid]
    for group in groups:
        try:
            os.chown(out, -1, group)
        except PermissionError:
            continue
        if out.stat().st_gid != initial.st_gid:
            break
    else:
        pytest.skip("No alternate group available to the current ordinary user")
    before = out.stat()
    content_library.cli("render-adaptive", "--compact", "harbor", "--wide", "lantern",
                        "--wide-from", 768, "--content", source, "--out", out, code=2)
    after = out.stat()
    assert (after.st_ino, after.st_uid, after.st_gid, after.st_mode) == (
        before.st_ino, before.st_uid, before.st_gid, before.st_mode)
    assert not list(out.iterdir())
