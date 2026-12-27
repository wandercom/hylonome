"""Versioned design evidence remains attributable after a local revision."""
import json
from tests.content_support import content_library
from tests.test_versions_assets import expected_hash


def test_revision_retains_untouched_source_and_restore_keeps_original(content_library):
    language = "harbor"
    previous = content_library.read(language)
    version = expected_hash(previous)
    root = content_library.path(language).parent / "provenance"
    root.mkdir()
    records = {
        "/style/color": {"kind": "source", "artifact": "artifact-fixture", "location": "/tokens/color"},
        "/style/color/paper/$value": {"kind": "chosen", "method": "Visual choice paper"}
    }
    (root / (version + ".json")).write_text(json.dumps(records))
    receipt = content_library.json("revise-language", language, "--changes",
                                    json.dumps({"/style/color/paper/$value": "#fefefe"}),
                                    "--reason", "Refine paper")
    result = json.loads((root / (receipt["version"] + ".json")).read_text())
    assert result["/style/color/paper/$value"] == {"kind": "chosen", "method": "Visual choice revise-language"}
    assert result["/style/color/ink/$value"] == records["/style/color"]
    restored = content_library.json("restore-language", language, version, "--reason", "Restore original")
    assert restored["version"] == version
    assert json.loads((root / (version + ".json")).read_text()) == records


def test_asset_save_retains_untouched_provenance(content_library, tmp_path):
    language = "harbor"
    version = expected_hash(content_library.read(language))
    root = content_library.path(language).parent / "provenance"
    root.mkdir()
    record = {"kind": "source", "artifact": "artifact-fixture", "location": "/tokens/color"}
    (root / (version + ".json")).write_text(json.dumps({"/style/color": record}))
    source = tmp_path / "sample-logo.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="#123456"/></svg>')
    artifact = content_library.json("import-artifact", "--file", source)["artifact"]
    content_library.json("promote", language, "--artifact", artifact, "--asset-id", "test-logo",
                         "--kind", "logo", "--variant", "primary")
    result = json.loads((root / (expected_hash(content_library.read(language)) + ".json")).read_text())
    assert result["/style/color/ink/$value"] == record
    assert result["/assets/test-logo/variants/primary/file"] == {"kind": "chosen", "method": "Visual choice asset"}
