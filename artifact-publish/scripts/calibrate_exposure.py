import argparse
import io
import os
from pathlib import Path

from check_blend_site import browser, ready


def median(source):
    from PIL import Image, ImageStat

    with Image.open(source) as image:
        return ImageStat.Stat(image.convert('L')).median[0]


def calibrate(site, reference, initial):
    if not reference or os.getenv('CALIBRATE_SKIP') == '1':
        return {'status': 'CALIBRATE_SKIP', 'exposure': initial}
    try:
        target = median(reference)
        if not target:
            raise ValueError('black reference')
        with browser(site) as (page, errors):
            ready(page)
            model = page.locator('model-viewer')
            best = {'status': 'approximate', 'error': float('inf'), 'exposure': initial}
            exposure = initial
            for iteration in range(5):
                model.evaluate('(element, value) => element.exposure = value', exposure)
                page.wait_for_timeout(360)
                observed = median(io.BytesIO(model.screenshot()))
                error = abs(observed / target - 1)
                if error < best['error']:
                    best.update(error=error, exposure=exposure, p50=observed, target=target)
                if error <= 0.1:
                    best['status'] = 'matched'
                    break
                exposure *= min(3, max(0.33, target / max(1, observed)))
            if errors:
                raise ValueError('viewer errors')
            return dict(best, rounds=iteration + 1)
    except Exception as exc:
        if not isinstance(exc, (OSError, ValueError, ImportError)) and not type(exc).__module__.startswith(
            'playwright.'
        ):
            raise
        return {'status': 'CALIBRATE_SKIP', 'reason': type(exc).__name__, 'exposure': initial}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('site', type=Path)
    parser.add_argument('reference', type=Path)
    parser.add_argument('--exposure', type=float, default=0.12)
    args = parser.parse_args()
    print(calibrate(args.site, args.reference, args.exposure))
