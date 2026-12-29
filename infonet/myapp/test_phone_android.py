"""DOC: phone_android#verification"""
import json
from unittest import TestCase

from .phone_android import bundle


ORIGIN = 'https://example.den-test.ts.net'


class AndroidBundleTests(TestCase):
    def test_script_bundle_uses_new_ids_and_only_one_enrollment(self):
        result = bundle(ORIGIN, 7)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(set(result), {'categories', 'version', 'compatibilityVersion'})
        self.assertEqual((result['version'], result['compatibilityVersion']), (92, 90))
        category, = result['categories']
        self.assertEqual(set(category), {'name', 'shortcuts'})
        self.assertEqual(category['name'], 'Den arrivals')
        for item, action in zip(category['shortcuts'], ('test', 'home', 'away'), strict=True):
            self.assertEqual(item['name'], 'Den ' + action.title())
            self.assertEqual(item['executionType'], 'scripting')
            self.assertNotIn('id', item)
            self.assertNotIn('authToken', item)
            self.assertTrue(item['excludeFromHistory'] and item['excludeFromFileSharing'])
            self.assertFalse(item['followRedirects'] or item['acceptCookies'] or item['waitForInternet'])
            script = item['codeOnPrepare']
            self.assertEqual(script.count(ORIGIN), 1)
            self.assertEqual(script.count('/control/phone/'), 1)
            self.assertIn(f'/control/phone/7/{action}/', script)
            self.assertIn('/control/listener/', script)
            self.assertNotIn('/control/action/', script)

    def test_exact_origin_and_id_required(self):
        for invalid in [None, [], 'https://testserver', ORIGIN + '/', ORIGIN + '?', ORIGIN + '#',
                        ORIGIN + ':443', ORIGIN + '.invalid', ORIGIN + '\n', ORIGIN.upper(),
                        'https://-example.den-test.ts.net', 'https://example.den-test-.ts.net',
                        'https://user@example.den-test.ts.net', 'https://' + 'a'*64 + '.den-test.ts.net',
                        'http://example.den-test.ts.net', 'http://localhost:8000',
                        'http://127.0.0.1:1023', 'http://127.0.0.1:65536', 'http://127.0.0.1:08080']:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                bundle(invalid, 1)
        for invalid in [0, True, -1, '1', 1.0, None, '1/home/', 9223372036854775808]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                bundle(ORIGIN, invalid)

    def test_preview_and_large_id_as_text(self):
        for port in (1024, 65535):
            origin = f'http://127.0.0.1:{port}'
            config = bundle(origin, 9223372036854775807)
            for shortcut in config['categories'][0]['shortcuts']:
                self.assertIn(origin, shortcut['codeOnPrepare'])
                self.assertIn('/control/phone/9223372036854775807/', shortcut['codeOnPrepare'])
