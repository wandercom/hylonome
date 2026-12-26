"""Standalone adaptive export checks: no browser, host, or real content."""
import hashlib
import json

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
    assert (out / "index.html").read_bytes() == (tmp_path / "h/index.html").read_bytes()
    assert (out / "index.html").read_bytes() == (tmp_path / "l/index.html").read_bytes()
    assert (out / "language.css").read_text() == (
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
