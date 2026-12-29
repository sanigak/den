"""DOC: fire_tv#relay"""
import unittest
from unittest.mock import patch

import httpx

if __package__:
    from . import relay
else:
    import relay


CONFIG = {'host': '192.168.50.10', 'peers': ['192.168.50.12'], 'port': 8767, 'token': 'a3' * 32}
COOKIE = '__Host-DenTV=' + CONFIG['token']
ORIGIN = 'https://station.example.ts.net'


class RelayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.requests = []
        self.mime = 'text/html'
        self.status = 200
        self.extra = {}

    def upstream(self, request):
        self.requests.append(request)
        headers = {'Content-Type': self.mime, 'Set-Cookie': 'upstream=value',
                   'Location': 'https://example.org/', **self.extra}
        return httpx.Response(self.status, headers=headers, stream=httpx.ByteStream(b'synthetic feed'))

    async def request(self, path='/tv/', *, method='GET', peer='127.0.0.1', lan=False,
                      cookie=COOKIE, headers=(), scheme='https', handler=None):
        app = relay.Relay(CONFIG, ORIGIN + '/', lan, httpx.MockTransport(handler or self.upstream))
        transport = httpx.ASGITransport(app=app, client=(peer, 1234))
        url = f'{scheme}://{app.host}:{app.port}{path}'
        fields = [('Cookie', cookie)] if cookie else []
        async with httpx.AsyncClient(transport=transport) as client:
            return await client.request(method, url, headers=fields + list(headers))

    def test_listener_and_bookmark(self):
        self.assertEqual(relay.listener(CONFIG)[:3], ('127.0.0.1', 8767, {'127.0.0.1'}))
        self.assertEqual(relay.listener(CONFIG, True)[:3], ('192.168.50.10', 8767, {'192.168.50.12'}))
        for change in ({'host': '0.0.0.0'}, {'host': '127.0.0.1'}, {'token': 'A' * 64},
                       {'peers': []}, {'peers': ['203.0.113.1']}, {'port': 8767.0}, {'extra': True}):
            with self.assertRaises(ValueError):
                relay.listener(CONFIG | change, True)
        for origin in ('http://station.example.ts.net', 'https://example.org', ORIGIN + ':443',
                       ORIGIN + '/path', 'https://user@station.example.ts.net', 'https://x..ts.net'):
            with self.assertRaises(ValueError):
                relay.Relay(CONFIG, origin)

    async def test_access(self):
        for change in ({'peer': CONFIG['peers'][0]}, {'lan': True}, {'lan': True, 'peer': '192.168.50.11'},
                       {'scheme': 'http'}, {'method': 'POST'}, {'method': 'HEAD'}, {'cookie': None},
                       {'cookie': COOKIE + '; additional=value'}, {'cookie': COOKIE[:-1] + 'b'},
                       {'headers': [('Cookie', COOKIE)]}, {'headers': [('Host', 'localhost:8767')]},
                       {'peer': '10.0.0.1', 'headers': [('X-Forwarded-For', '127.0.0.1')]}):
            with self.subTest(change=change):
                response = await self.request(**change)
                self.assertEqual(response.status_code, 403)
        self.assertFalse(self.requests)
        response = await self.request(lan=True, peer=CONFIG['peers'][0])
        self.assertEqual(response.status_code, 200)

    async def test_reject_nonplayer_and_ambiguous_paths(self):
        for path in ('/', '/projects/1/', '/tv/?x', '/tv/program/', '/tv/program/?v=1',
                     '/tv/program/?v=2&v=2', '/%74v/', '/tv%2f', '/tv//', '/static/den/tv.js?v=30',
                     '/static/den/tv/%2e%2e/base.jpg', '/static/den/tv/subdir/file.jpg',
                     '/static/den/tv/a.jpg?x', '/static/den/tv/b.svg'):
            with self.subTest(path=path):
                self.assertEqual((await self.request(path)).status_code, 403)
        self.assertFalse(self.requests)

    async def test_routes_and_header_isolation(self):
        routes = {'/tv/': 'text/html', '/tv/library/': 'application/json',
                  '/tv/program/?v=2': 'application/json', '/static/den/tv.js?v=3': 'text/javascript',
                  '/static/den/tv.css?v=3': 'text/css', '/static/images/favicon.ico': 'image/x-icon',
                  '/static/den/tv/cats/cat-1.jpg': 'image/jpeg', '/static/den/tv/chelsea.png': 'image/png'}
        for path, self.mime in routes.items():
            response = await self.request(path, headers=[('Authorization', 'example'), ('Forwarded', 'test')])
            self.assertEqual(response.content, b'synthetic feed')
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertIn("img-src 'self' data:", response.headers['content-security-policy'])
            self.assertNotIn('set-cookie', response.headers)
            self.assertNotIn('location', response.headers)
            upstream = self.requests[-1]
            self.assertEqual(str(upstream.url), ORIGIN + path)
            self.assertEqual(upstream.headers['accept-encoding'], 'identity')
            self.assertFalse({'authorization', 'cookie', 'forwarded'}.intersection(upstream.headers))

    async def test_upstream_failures(self):
        for self.status, self.mime, self.extra in (
                (302, 'text/html', {}), (503, 'text/html', {}), (200, 'application/json', {}),
                (200, 'text/html', {'Content-Encoding': 'gzip'}),
                (200, 'text/html', {'Content-Length': str(relay.MAX_BYTES + 1)})):
            response = await self.request()
            self.assertEqual((response.status_code, response.content), (502, b'Unavailable'))
        self.assertEqual(len(self.requests), 5)
        self.extra = {}
        with patch.object(relay, 'MAX_BYTES', 4):
            self.assertEqual((await self.request()).status_code, 502)

        def timeout(request):
            raise httpx.ReadTimeout('private upstream error')

        response = await self.request(handler=timeout)
        self.assertEqual((response.status_code, response.content), (502, b'Unavailable'))


if __name__ == '__main__':
    unittest.main()
