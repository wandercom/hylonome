"""B11: a packaged image needs a binding in a treatment to satisfy inventory."""

import pytest

from tests.m4_support import inventory_check, inventory_document, only_missing, site_repository
from tests.support import FIXTURES, package_asset, pointer_value
from tests.test_validation import VALID_VARIANT, set_variant
from tests.test_versions_assets import bind_font


@pytest.fixture
def site(tmp_path):
    return site_repository(tmp_path)


@pytest.fixture
def mist_language(library, language):
    # The shared fixture already binds images in several media slots. Reuse its
    # packaged primary SVG without letting those bindings satisfy the request.
    for component in language["components"].values():
        component["assets"].clear()
    primary = language["assets"]["fixture-image"]["variants"]["primary"]
    language["assets"].clear()
    night = (FIXTURES / "viewbox-image.svg").read_bytes()
    package_asset(library, language, "mist", "image", night, variant="night")
    language["assets"]["mist"]["variants"]["primary"] = primary
    return language


def assert_missing_image(library, language, site, *requests, index=0):
    library.write(language)
    library.validate(accepted=True)
    inventory = inventory_document(assets=requests)
    inventory["pages"][0]["id"] = "grove"
    missing = only_missing(inventory_check(library, site, inventory, accepted=False))
    assert missing["rule"] == "inventory-asset"
    assert missing["pointer"] == f"/pages/0/assets/{index}"
    assert missing["observed"] == requests[index]
    assert missing["scope"] == f"grove/asset/{requests[index]}"
    assert not missing.get("exception")


def test_asset_metadata_does_not_bind_an_image(library, mist_language, site):
    mist_language["assets"]["mist"]["meta"] = {"background-image": "asset:mist:primary"}
    assert_missing_image(library, mist_language, site, "image")


def test_style_extension_notes_do_not_bind_the_primary_variant(library, mist_language, site):
    mist_language["style"]["$extensions"] = {"notes": {"background-image": "asset:mist:primary"}}
    assert_missing_image(library, mist_language, site, "image:primary")


def test_color_token_extension_does_not_make_the_night_variant_available(library, mist_language, site):
    mist_language["style"]["color"]["ink"]["$extensions"] = {"background-image": "asset:mist:primary"}
    assert_missing_image(library, mist_language, site, "image:night")


def test_bound_dawn_covers_image_but_provenance_cannot_supply_mist_night(library, mist_language, site):
    dawn = (FIXTURES / "mark.svg").read_bytes().replace(b"#123456", b"#ffcc88")
    package_asset(library, mist_language, "dawn", "image", dawn)
    mist_language["components"]["card"]["properties"]["background-image"] = "asset:dawn:primary"
    mist_language["provenance"] = {
        "/components/card/properties/background-image": {"kind": "chosen", "background-image": "asset:mist:primary"},
    }
    assert_missing_image(library, mist_language, site, "image", "image:night", index=1)


@pytest.mark.parametrize("pointer", [
    "/roles/title/neutral",
    "/components/listing-card/properties",
    "/components/listing-card/states/hover",
    "/components/listing-card/slots/title/properties",
    "/components/listing-card/slots/title/states/hover",
    "/components/listing-card/parts/stack",
    "/overrides/0/properties",
])
def test_background_binding_makes_other_packaged_variants_available(library, mist_language, site, pointer):
    set_variant(mist_language, VALID_VARIANT)
    component = mist_language["components"]["listing-card"]
    component["states"] = {"hover": {}}
    component["slots"]["title"] = {"properties": {}, "states": {"hover": {}}}
    component["parts"] = {"stack": {}}
    mist_language["overrides"] = [{"scope": "listing-card.title@md", "reason": "Wide title", "properties": {}}]
    pointer_value(mist_language, pointer)["background-image"] = "asset:mist:primary"
    library.write(mist_language)
    inventory = inventory_document("listing-card", slots=("title",), assets=("image", "image:primary", "image:night"))
    report = inventory_check(library, site, inventory, accepted=True)
    assert not [f for f in report["findings"] if f["type"] in {"missing", "violation"}], report


def test_media_and_font_bindings_still_count_without_a_background(library, mist_language, site, tmp_path):
    mist_language["components"]["card"]["assets"]["media"] = "mist:primary"
    bind_font(library, mist_language, tmp_path)
    inventory = inventory_document(assets=("image:night", "font:regular"))
    report = inventory_check(library, site, inventory, accepted=True)
    assert not [f for f in report["findings"] if f["type"] in {"missing", "violation"}], report


@pytest.mark.parametrize("variant", ["primary", "night"])
@pytest.mark.parametrize("damage", ["absent", "wrong-hash"])
def test_bound_and_requested_image_files_must_be_packaged(library, mist_language, site, variant, damage):
    mist_language["components"]["card"]["properties"]["background-image"] = "asset:mist:primary"
    library.write(mist_language)
    library.validate(accepted=True)
    detail = mist_language["assets"]["mist"]["variants"][variant]
    packaged = library.path().parent / "assets" / detail["file"]
    if damage == "absent":
        packaged.unlink()
    else:
        packaged.write_bytes(packaged.read_bytes() + b"\n")
    inventory = inventory_document(assets=("image:night",))
    report = inventory_check(library, site, inventory, accepted=False)
    # A language finding about the file alone cannot account for the site's unmet request.
    missing = [f for f in report["findings"] if f["source"] == "inventory" and f["type"] == "missing"]
    assert [(f["rule"], f["pointer"], f["observed"]) for f in missing] == [
        ("inventory-asset", "/pages/0/assets/0", "image:night")]
    assert not missing[0].get("exception")
