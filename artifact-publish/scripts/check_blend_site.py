import argparse
import os
import threading
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def browser(target):
    from playwright.sync_api import sync_playwright

    server = None
    url = str(target)
    if not url.startswith(('https://', 'http://')):
        if not (Path(target) / 'index.html').is_file():
            raise FileNotFoundError('expected site directory')
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(target)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{server.server_port}/'
    try:
        with sync_playwright() as playwright:
            executable = os.getenv('CHROME')
            if not executable and not Path(playwright.chromium.executable_path).exists():
                executable = next(
                    (
                        path
                        for path in (
                            r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                            r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                            '/usr/bin/chromium',
                            '/usr/bin/google-chrome',
                        )
                        if Path(path).exists()
                    ),
                    None,
                )
            chrome = playwright.chromium.launch(
                executable_path=executable,
                headless=True,
                args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
            )
            page = chrome.new_page(viewport={'width': 1360, 'height': 920})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda event: errors.append(event.text) if event.type == 'error' else None)
            page.on(
                'response',
                lambda response: errors.append(str(response.status)) if response.status >= 400 else None,
            )
            if server:
                page.route(
                    '**/*',
                    lambda route: route.continue_() if route.request.url.startswith(url) else route.abort(),
                )
            page.goto(url, timeout=180000)
            yield page, errors
            chrome.close()
    finally:
        if server:
            server.shutdown()
            server.server_close()


def ready(page):
    page.wait_for_function("document.querySelector('model-viewer')?.loaded === true", timeout=60000)
    page.locator('model-viewer').scroll_into_view_if_needed()
    page.wait_for_timeout(550)


def check(target, screenshot=None, game=False, delay=45):
    with browser(target) as (page, errors):
        if game:
            page.wait_for_timeout(delay * 1000)
            page.locator('canvas').first.wait_for(state='visible')
        elif page.locator('#cards').count():
            count = page.locator('#cards button').count()
            if not count:
                raise RuntimeError('empty catalog')
            index = page.evaluate('content.cases.findIndex(item => item.models.some(model => model.glb))')
            page.locator('#cards button').nth(max(0, index)).click()
        if page.locator('model-viewer').count():
            ready(page)
            model = page.locator('model-viewer')
            initial = model.screenshot()
            page.get_by_role('button', name='侧视', exact=True).click()
            page.wait_for_function(
                'Math.abs(document.querySelector("model-viewer").getCameraOrbit().theta - Math.PI/2) < 0.01'
            )
            if initial == model.screenshot():
                errors.append('camera changed but frame stayed identical')
        if screenshot:
            page.screenshot(path=screenshot)
        broken = page.locator('img').evaluate_all(
            'imgs => imgs.filter(img => img.src && img.complete && !img.naturalWidth).length'
        )
        if errors or broken:
            raise RuntimeError(f'{len(errors)} page errors, {broken} broken images: {errors[:3]}')
        print('OK', page.title())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('target')
    parser.add_argument('--screenshot')
    parser.add_argument('--game', action='store_true')
    parser.add_argument('--delay', type=int, default=45)
    args = parser.parse_args()
    check(args.target, args.screenshot, args.game, args.delay)
