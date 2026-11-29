"""Confere as quatro páginas em Chromium, sem alterar o site."""
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen
from xml.etree import ElementTree

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8765/"
PUBLIC = "https://vicccviccc.github.io/ifrncangVRGP/"
PAGES = ["index.html", "giras-da-paz.html", "projeto-2.html", "projeto-3.html"]


def check_metadata(page, filename):
    canonical = PUBLIC + ("" if filename == "index.html" else filename)
    assert page.locator('link[rel="canonical"]').get_attribute("href") == canonical
    assert page.locator('meta[property="og:url"]').get_attribute("content") == canonical
    assert page.locator('meta[property="og:title"]').get_attribute("content") == page.title()
    assert page.locator('meta[property="og:description"]').get_attribute("content") == page.locator('meta[name="description"]').get_attribute("content")


def check_layout(page, filename, width):
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(URL + filename, wait_until="load")
    check_metadata(page, filename)
    assert page.locator("main").is_visible()
    assert page.locator("main").get_attribute("tabindex") == "-1"
    assert page.locator("h1").count() == 1
    assert page.locator('img:not([src=""])').evaluate_all(
        "images => images.every(img => img.hasAttribute('alt'))"
    )
    # Verifica o menu em todos os pontos de quebra, sem mudar o CSS.
    menu = page.locator(".menu-toggle")
    nav = page.locator("#main-nav")
    if width <= 900:
        assert menu.is_visible()
        assert nav.evaluate("node => node.inert")
        menu.click()
        assert menu.get_attribute("aria-expanded") == "true"
        assert not nav.evaluate("node => node.inert")
        nav.locator("a").first.focus()
        page.keyboard.press("Escape")
        assert menu.get_attribute("aria-expanded") == "false"
        assert nav.evaluate("node => node.inert")
        assert menu.evaluate("node => node === document.activeElement")
        menu.click()
        page.set_viewport_size({"width": 1024, "height": 850})
        page.wait_for_function("!document.querySelector('#main-nav').inert")
        assert menu.get_attribute("aria-expanded") == "false"
        page.set_viewport_size({"width": width, "height": 850})
        page.wait_for_function("document.querySelector('#main-nav').inert")
    else:
        assert not menu.is_visible()
        assert not nav.evaluate("node => node.inert")
    page.locator(".skip-link").focus()
    page.keyboard.press("Enter")
    assert page.locator("main").evaluate("node => node === document.activeElement")
    # Verifica se as imagens principais realmente carregam.
    hero = page.locator("main img").first
    assert hero.evaluate("img => img.complete && img.naturalWidth > 0")
    return page.evaluate("({ viewport: innerWidth, documento: document.documentElement.scrollWidth })")


def check_gallery(page, filename):
    page.goto(URL + filename, wait_until="load")
    tiles = page.locator("[data-gallery] .gallery-tile")
    if not tiles.count():
        assert filename == "index.html"
        return
    tile = tiles.first
    tile.click()
    dialog = page.locator(".lightbox")
    assert dialog.is_visible()
    assert dialog.get_attribute("aria-hidden") == "false"
    assert page.locator("main").evaluate("node => node.inert")
    close = dialog.locator(".lightbox__close")
    next_photo = dialog.locator(".lightbox__next")
    assert close.evaluate("node => node === document.activeElement")
    page.keyboard.press("Shift+Tab")
    assert next_photo.evaluate("node => node === document.activeElement")
    page.keyboard.press("Tab")
    assert close.evaluate("node => node === document.activeElement")
    image = dialog.locator("img")
    first_src = image.get_attribute("src")
    page.keyboard.press("ArrowRight")
    assert image.get_attribute("src") != first_src
    page.keyboard.press("ArrowLeft")
    assert image.get_attribute("src") == first_src
    next_photo.click()
    assert image.get_attribute("src") != first_src
    assert dialog.locator(".lightbox__counter").get_attribute("aria-live") == "polite"
    page.keyboard.press("Escape")
    assert not dialog.is_visible()
    assert not page.locator("main").evaluate("node => node.inert")
    assert tile.evaluate("node => node === document.activeElement")


def main():
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [loc.text for loc in ElementTree.parse(ROOT / "sitemap.xml").findall("s:url/s:loc", ns)]
    assert urls == [PUBLIC] + [PUBLIC + path for path in PAGES[1:]]
    server = subprocess.Popen([sys.executable, "-m", "http.server", "8765", "--bind", "127.0.0.1"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                with urlopen(URL, timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Servidor local indisponível")
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            # O teste usa movimento reduzido para evitar esperas pelas animações.
            context = browser.new_context(reduced_motion="reduce")
            context.route("https://fonts.googleapis.com/**", lambda route: route.abort())
            context.route("https://fonts.gstatic.com/**", lambda route: route.abort())
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            for filename in PAGES:
                for width in [360, 390, 768, 900, 901, 1024, 1440]:
                    layout = check_layout(page, filename, width)
                    print(f"{filename} {width}px: {layout}", flush=True)
                for width in [390, 1440]:
                    page.set_viewport_size({"width": width, "height": 850})
                    check_gallery(page, filename)
            page.goto(URL + "index.html")
            for filename in PAGES[1:]:
                page.locator(f'.landing-project[href="{filename}"]').click()
                page.wait_for_url(URL + filename)
                page.goto(URL + "index.html")
            assert not errors, errors
            context.close()
            # Confere também a transição original, sem movimento reduzido.
            page = browser.new_page(viewport={"width": 1440, "height": 850})
            page.route("https://fonts.googleapis.com/**", lambda route: route.abort())
            page.route("https://fonts.gstatic.com/**", lambda route: route.abort())
            page.goto(URL + "index.html")
            page.locator('.landing-project[href="giras-da-paz.html"]').click()
            page.wait_for_url(URL + "giras-da-paz.html")
            browser.close()
        print("Verificações concluídas.", flush=True)
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    main()
