"""DOC: room_chart#verification"""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import sys
import tempfile
import unittest

if __package__:
    from .room_chart import render
else:
    from room_chart import render


ROW = dict(title='Observation', note='One minute missing.', start='2099-01-01T23:59:00',
           minutes=[0, None, 30, 60] + [0] * 116)


class ChartTests(unittest.TestCase):
    def test_coverage_percent_and_midnight(self):
        page = render('Test', [], [ROW, {**ROW, 'minutes': [None] * 60, 'note': ''}])
        self.assertIn('1.3% active', page)
        self.assertIn('1m 30s active · 1m missing', page)
        self.assertIn('Jan 02, 2099', page)
        self.assertIn('No observations', page)
        self.assertIn('1h missing', page)
        self.assertEqual(page.count('role="slider"'), 2)

    def test_escaping_and_script_policy(self):
        attack = '</script><script>alert(1)</script>'
        page = render(attack, [attack], [{**ROW, 'title': attack, 'note': attack}])
        self.assertNotIn(attack, page)
        self.assertNotIn('unsafe-inline', page)
        self.assertIn("connect-src 'none'", page)
        self.assertNotIn('<audio', page)
        self.assertNotIn(' src=', page)
        self.assertNotIn(' href=', page)
        for tag in ('style', 'script'):
            text, = re.findall(f'<{tag}>(.*?)</{tag}>', page, re.S)
            digest = b64encode(sha256(text.encode('utf-8')).digest()).decode('ascii')
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)

    def test_invalid_fields_excluded(self):
        for changes in [dict(samples=b'private'), dict(note='\n'), dict(title=''), dict(start='2099-02-29'),
                        dict(start='2099-01-01 00:00:00'), dict(start='2099-01-01T00:00:00Z'),
                        dict(start='9999-12-31T23:59:59')]:
            with self.assertRaises(ValueError):
                render('Test', [], [{**ROW, **changes}])
        for args in [('', [], [ROW]), ('Title', [''], [ROW]), ('Title', [], []), ('Title', 'Title', [ROW])]:
            with self.assertRaises(ValueError):
                render(*args)

    def test_only_minute_counts(self):
        for minutes in [[], [0] * 1441, [False], [1.2], [-1], [61], ['30'], b'private']:
            with self.assertRaises(ValueError):
                render('Test', [], [{**ROW, 'minutes': minutes}])
        for n in (1, 60, 1440):
            self.assertIn('100.0% active', render('Test', [], [{**ROW, 'minutes': [60] * n}]))


def browser_checks():
    from playwright.sync_api import sync_playwright

    if not __debug__:
        raise RuntimeError('Run browser checks without Python optimization.')
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        path = Path(tmp) / 'chart.html'
        full_day = {**ROW, 'title': 'Full day', 'minutes': [60, 30, 0, None] * 360}
        path.write_text(render('Test', ['Synthetic data.'], [ROW, full_day]), encoding='utf-8')
        browser = playwright.chromium.launch(headless=True)
        try:
            for width in (320, 390, 992, 1366):
                errors = []
                page = browser.new_page(viewport=dict(width=width, height=900), has_touch=True,
                                        is_mobile=width < 992, timezone_id='Pacific/Honolulu')
                page.set_default_timeout(4000)
                page.route('**/*', lambda route: route.continue_() if route.request.url == path.as_uri()
                           else route.abort())
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('request', lambda req: errors.append('External request') if req.url != path.as_uri() else None)
                page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
                page.goto(path.as_uri())
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                charts = page.locator('section')
                chart = charts.first
                canvas = chart.get_by_role('slider')
                assert '11:59 PM' in canvas.get_attribute('aria-valuetext')
                canvas.press('ArrowRight')
                assert 'Jan 2 · 12:00 AM, Missing' == canvas.get_attribute('aria-valuetext')
                chart.locator('.next').click()
                assert '30s active' in chart.locator('output').inner_text()
                canvas.press('End')
                assert chart.locator('.next').is_disabled()
                canvas.press('Home')
                assert chart.locator('.back').is_disabled()
                canvas.tap(position=dict(x=canvas.bounding_box()['width'] * .502, y=30))
                assert abs(int(canvas.get_attribute('aria-valuenow')) - 60) <= 1
                chart.locator('.zoom').click()
                assert chart.locator('.zoom').get_attribute('aria-pressed') == 'true'
                canvas.hover(position=dict(x=2, y=40))
                assert abs(int(canvas.get_attribute('aria-valuenow')) - 30) <= 1
                assert charts.last.locator('canvas').get_attribute('aria-valuenow') == '0'
                assert not errors, errors
                page.close()
                print(f'Offline chart passed at {width}px')
        finally:
            browser.close()


if __name__ == '__main__':
    if sys.argv[1:] == ['--browser']:
        browser_checks()
    else:
        unittest.main()
