"""DOC: door_review#verification"""
from base64 import b64decode, b64encode
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
import unittest
import wave

if __package__:
    from . import door_review
else:
    import door_review


def example(n=0):
    pulse = b'\x00\x80' if n % 2 == 0 else b'\xff\x7f'
    return {'at': f'2032-01-09T17:42:{n:02}.104', 'group': 'Synthetic evening',
            'samples': bytes(20000) + pulse + bytes(27998)}


def payload(page):
    return json.loads(unescape(page.split('<div hidden id="events">')[1].split('</div>')[0]))


class WorksheetTests(unittest.TestCase):
    def test_synthetic_wav_and_time(self):
        event = example()
        midnight = dict(example(1), at='2032-01-09T00:00:01.046')
        noon = dict(example(2), at='2032-01-09T12:00:11.912')
        first, second, third = payload(door_review.render([event, midnight, noon]))
        self.assertEqual(first['at'], event['at'])
        self.assertEqual(first['group'], event['group'])
        self.assertEqual(first['time'], '5:42:00.104 PM')
        self.assertEqual(second['time'], '12:00:01.046 AM')
        self.assertEqual(third['time'], '12:00:11.912 PM')
        self.assertEqual(first['seconds'], 3)
        self.assertEqual(len(first['bars']), 96)
        self.assertEqual(first['bars'].index(max(first['bars'])), 40)
        with wave.open(BytesIO(b64decode(first['wav'])), 'rb') as audio:
            self.assertEqual((audio.getnchannels(), audio.getframerate(), audio.getsampwidth()), (1, 8000, 2))
            self.assertEqual(audio.readframes(24000), event['samples'])

    def test_strict_limits_and_private_validation_errors(self):
        clip = example()
        changed = [
            dict(at='private'), dict(at='2032-02-31T05:00:00.000'), dict(at='2032-11-01T01:30:00.000Z'),
            dict(at=1), dict(group=' '), dict(group='private\nname'), dict(group='a' * 101),
            dict(samples=bytes(7998)), dict(samples=bytes(8001)), dict(samples=bytes(80002)),
            dict(samples='private'), dict(extra='private'),
        ]
        cases = [None, [], {}, [None], [clip, clip], [example(i) for i in range(41)]]
        for events in cases + [[{**clip, **change}] for change in changed]:
            with self.assertRaises(ValueError) as caught:
                door_review.render(events)
            self.assertNotIn('private', str(caught.exception))
        self.assertEqual(len(payload(door_review.render([example(i) for i in range(40)]))), 40)
        event = dict(example(), samples=bytes(8000))
        last = dict(example(1), samples=bytes(80000))
        self.assertEqual([c['seconds'] for c in payload(door_review.render([event, last]))], [.5, 5])

    def test_injection_and_content_policy(self):
        injected = '</div><script>alert(0)</script>&amp;{}'
        page = door_review.render([dict(example(), group=injected)])
        self.assertNotIn(injected, page)
        self.assertEqual(page.count('<script>'), 1)
        self.assertEqual(payload(page)[0]['group'], injected)
        self.assertIn("default-src 'none'; connect-src 'none'", page)
        self.assertIn('media-src data:', page)
        for absent in ('unsafe-inline', 'autoplay', 'innerHTML', 'localStorage', 'fetch(', 'getUserMedia'):
            self.assertNotIn(absent, page)
        for tag in ['script', 'style']:
            text = re.search(f'<{tag}>(.*?)</{tag}>', page, flags=re.DOTALL)[1]
            digest = b64encode(sha256(text.encode('utf-8')).digest()).decode('ascii')
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)


def browser_check():
    from playwright.sync_api import sync_playwright
    events = [example(i) for i in range(5)]
    events[0]['group'] = '</div><script>alert(1)</script>'
    events[1]['group'] = 'A' * 100
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as playwright:
        path = Path(temp) / 'synthetic.html'
        path.write_text(door_review.render(events), encoding='utf-8')
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(4000)
            problems = []
            page.on('pageerror', lambda e: problems.append(str(e)))
            page.on('console', lambda e: problems.append(e.text) if e.type == 'error' else None)
            page.route('**/*', lambda route: route.abort() if route.request.url.startswith(('http:', 'https:'))
                       else route.continue_())
            page.add_init_script('window.sessions = []; window.Audio = class extends Audio {'
                                 'constructor(url) { super(url); window.sessions.push(this); }};')
            page.goto(path.as_uri())
            assert page.locator('#group').inner_text() == events[0]['group']
            assert page.locator('#progress').evaluate('p => p.value === 0')
            assert page.locator('#save').is_disabled()
            assert page.evaluate('sessions.length') == 0
            page.locator('#play').click()
            page.wait_for_function('sessions.length === 1 && !sessions[0].paused')
            page.locator('[data-label=open]').click()
            assert page.evaluate('sessions.length === 1 && sessions[0].paused')
            for width in (320, 390, 1024):
                page.set_viewport_size({'width': width, 'height': 760})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.keyboard.press('2')
            page.keyboard.press('3')
            page.locator('#previous').click()
            page.locator('#clear').click()
            page.locator('#next').click()
            page.keyboard.press('4')
            page.keyboard.press('3')
            assert page.locator('#count').inner_text() == '4 of 5 labeled'
            assert page.evaluate('sessions.length') == 1
            with page.expect_download() as result:
                page.locator('#save').click()
            download = result.value
            assert download.suggested_filename == 'door-labels.json'
            saved = json.loads(download.path().read_text(encoding='utf-8'))
            assert saved == [dict(at=events[n]['at'], label=label)
                             for n, label in [(0, 'open'), (1, 'close'), (3, 'unsure'), (4, 'other')]]
            assert not problems, problems
        finally:
            browser.close()


if __name__ == '__main__':
    unittest.main()
