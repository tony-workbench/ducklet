"""Makes the pictures of the README and the docs from the recorded demo, in a headless browser.

    python tests/ui/make_pictures.py

Plays docs/demo with Mia at 1280 x 800 and saves docs/img/write.webp, trace.webp, explain.webp and write.jpg (the
picture a shared link shows).
"""

from __future__ import annotations

import argparse
import base64
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from check_demo import SIZES, Visit, serve
from uikit import SETTLED, Clips, open_browser, playwright

if TYPE_CHECKING:
    from playwright.sync_api import Page

ROOT = Path(__file__).resolve().parents[2]
IMAGES = ROOT / "docs" / "img"
MOST_BYTES = 200_000
PLAIN = """() => { const s = new CSSStyleSheet();
  s.replaceSync('.demo-banner { display: none !important } .demo-next { outline: 0 !important; animation: none !important }');
  document.adoptedStyleSheets = [s]; }"""
ENCODE = """async ([src, kind, quality]) => { const img = new Image(); img.src = src; await img.decode();
  const c = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height });
  c.getContext('2d').drawImage(img, 0, 0);
  return c.toDataURL(kind, quality); }"""
# The moment of each picture: what is on the page then.
MOMENTS = {
    "write": ".code-page:has(.editor) .status-line.pass",
    "trace": ".status-line.ask .say-box",
    "explain": ".session:not(.busy) .bubble[data-status=vague]",
}


def save(lab: Page, png: bytes, name: str, kind: str, quality: float) -> None:
    src = "data:image/png;base64," + base64.b64encode(png).decode()
    data = base64.b64decode(lab.evaluate(ENCODE, [src, f"image/{kind}", quality]).split(",", 1)[1])
    if len(data) > MOST_BYTES:
        raise ValueError(f"{name} is {len(data)} bytes, more than {MOST_BYTES}")
    (IMAGES / name).write_bytes(data)
    print(f"docs/img/{name}: {len(data) // 1024} KB")


def take(page: Page, lab: Page, name: str) -> None:
    page.wait_for_timeout(1500)
    page.evaluate(PLAIN)
    page.evaluate(SETTLED)
    page.evaluate("scrollTo(0, 0)")
    png = page.screenshot()
    save(lab, png, f"{name}.webp", "webp", 0.85)
    if name == "write":
        save(lab, png, "write.jpg", "jpeg", 0.85)


def play(page: Page, lab: Page, url: str) -> None:
    visit = Visit(page, url, "mia", "desktop", Path(tempfile.mkdtemp(prefix="ducklet-img-")))
    visit.pick()
    left, ring = dict(MOMENTS), page.locator(".demo-next")
    for _ in range(400):
        name = next(iter(left), "")
        if not name:
            return
        if page.locator(left[name]).count():
            take(page, lab, name)
            del left[name]
            continue
        if ring.count() and ring.first.is_visible() and ring.first.is_enabled():
            ring.first.click()
        page.wait_for_timeout(300)
    raise TimeoutError(f"the demo never came to {', '.join(left)}")


def main() -> int:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    start = playwright().sync_playwright
    server, url = serve()
    clips = Clips()
    try:
        with start() as p:
            browser = open_browser(p)
            lab = browser.new_page()
            context = browser.new_context(viewport=SIZES["desktop"])  # type: ignore[arg-type]
            page = context.new_page()
            page.route("**/assets/**/*.mp4", clips.handle)
            play(page, lab, url)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
