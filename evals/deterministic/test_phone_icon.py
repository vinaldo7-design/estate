"""The Estate icon (Mr Nair, 2026-12-11): PNGs at the sizes iOS and the
manifest ask for, purpose "any" (the tips run close to the edges)."""
import json

from estate.ops import phone


def test_the_icon_files_are_the_sizes_they_say():
    for n in (32, 180, 192, 512):
        data = (phone.APP / f"icon-{n}.png").read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(data[16:20], "big") == n and int.from_bytes(data[20:24], "big") == n


def test_the_manifest_and_page_point_at_the_pngs():
    icons = json.loads((phone.APP / "manifest.webmanifest").read_text())["icons"]
    assert {(i["src"], i["sizes"], i["purpose"]) for i in icons} == {
        ("/phone/icon-192.png", "192x192", "any"), ("/phone/icon-512.png", "512x512", "any")}
    page = (phone.APP / "index.html").read_text()
    assert 'rel="apple-touch-icon" href="/phone/icon-180.png"' in page
    assert 'rel="icon" href="/phone/icon-32.png"' in page


def test_the_app_is_called_the_estate_and_its_key_screen_names_no_command():
    page = (phone.APP / "index.html").read_text()
    manifest = json.loads((phone.APP / "manifest.webmanifest").read_text())
    assert manifest["name"] == manifest["short_name"] == "The Estate"
    assert "<title>The Estate</title>" in page and 'apple-mobile-web-app-title" content="The Estate"' in page
    lock = page[page.index('id="ph-lock"'):page.index("</section>", page.index('id="ph-lock"'))]
    assert "THE ESTATE" in lock and "estate phone" not in lock and "<code>" not in lock
