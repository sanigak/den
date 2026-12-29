"""DOC: fire_tv#relay"""
import argparse
import asyncio
import hmac
from ipaddress import IPv4Address, IPv4Network
import json
import logging
import os
from pathlib import Path
import re
import sys

import httpx
import uvicorn


BOOKMARK = Path(__file__).resolve().parents[2] / 'deploy' / 'live-url.txt'
NETWORKS = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
MAX_BYTES = 8 * 1024 * 1024
ROUTES = {
    b'/tv/': (b'text/html',),
    b'/tv/library/': (b'application/json',),
    b'/tv/program/?v=2': (b'application/json',),
    b'/static/den/tv.js?v=3': (b'text/javascript', b'application/javascript'),
    b'/static/den/tv.css?v=3': (b'text/css',),
    b'/static/images/favicon.ico': (b'image/x-icon', b'image/vnd.microsoft.icon'),
}
IMAGE = re.compile(rb'/static/den/tv/(?:(?:meals|venues|cats|scenery)/)?[a-zA-Z0-9_-]{1,128}\.(jpe?g|png|webp)')
HEADERS = [
    (b'cache-control', b'no-store'),
    (b'x-content-type-options', b'nosniff'),
    (b'x-frame-options', b'DENY'),
    (b'referrer-policy', b'no-referrer'),
    (b'content-security-policy', b"default-src 'none'; script-src 'self'; style-src 'self'; "
     b"img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
]


def private_address(value):
    if not isinstance(value, str) or not any(IPv4Address(value) in net for net in NETWORKS):
        raise ValueError
    return value


def listener(config, lan=False):
    if not isinstance(config, dict) or set(config) != {'host', 'peers', 'port', 'token'}:
        raise ValueError
    host = private_address(config['host'])
    peers, port, token = config['peers'], config['port'], config['token']
    if not isinstance(peers, list) or (lan and not peers) or type(port) is not int or port != 8767:
        raise ValueError
    allowed = frozenset(map(private_address, peers))
    if not isinstance(token, str) or not re.fullmatch('[0-9a-f]{64}', token):
        raise ValueError
    if not lan:
        host, allowed = '127.0.0.1', frozenset({'127.0.0.1'})
    return host, port, allowed, token


class Relay:
    def __init__(self, config, origin, lan=False, transport=None):
        self.host, self.port, self.peers, token = listener(config, lan)
        self.authority = f'{self.host}:{self.port}'.encode('ascii')
        self.cookie = f'__Host-DenTV={token}'.encode('ascii')
        self.origin = origin.removesuffix('/')
        if len(self.origin) > 261 or not re.fullmatch(
                r'https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+ts\.net', self.origin):
            raise ValueError
        self.transport = transport

    def authorized(self, scope):
        def values(name):
            return [value for key, value in scope['headers'] if key == name]

        cookies = values(b'cookie')
        return (scope['type'] == 'http' and scope['scheme'] == 'https' and scope['method'] == 'GET'
                and scope.get('client') and scope['client'][0] in self.peers
                and values(b'host') == [self.authority] and len(cookies) == 1
                and hmac.compare_digest(cookies[0], self.cookie)
                and not values(b'transfer-encoding') and values(b'content-length') in ([], [b'0']))

    async def fetch(self, target, types):
        url = self.origin + target.decode('ascii')
        async with asyncio.timeout(8), httpx.AsyncClient(
                trust_env=False, verify=True, follow_redirects=False, transport=self.transport) as client:
            async with client.stream('GET', url, headers={'Accept-Encoding': 'identity'}) as response:
                mime = response.headers.get('content-type', '').split(';')[0].strip().lower().encode('ascii')
                if (response.status_code != 200 or mime not in types
                        or response.headers.get('content-encoding', 'identity') != 'identity'
                        or int(response.headers.get('content-length', 0)) > MAX_BYTES):
                    raise ValueError
                body = bytearray()
                async for chunk in response.aiter_raw():
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise ValueError
                    body.extend(chunk)
                if not mime.startswith(b'image/'):
                    mime += b'; charset=utf-8'
                return mime, bytes(body)

    async def __call__(self, scope, receive, send):
        status, mime, body = 403, b'text/plain', b'Unavailable'
        if self.authorized(scope):
            query = scope['query_string']
            target = scope['raw_path'] + (b'?' + query if query else b'')
            types = ROUTES.get(target)
            if image := IMAGE.fullmatch(target):
                types = (b'image/' + (b'jpeg' if image[1] == b'jpg' else image[1]),)
            if types:
                try:
                    mime, body = await self.fetch(target, types)
                    status = 200
                except (httpx.HTTPError, OSError, ValueError):
                    status = 502
        headers = HEADERS + [(b'content-type', mime), (b'content-length', str(len(body)).encode())]
        await send({'type': 'http.response.start', 'status': status, 'headers': headers})
        await send({'type': 'http.response.body', 'body': body})


def main():
    parser = argparse.ArgumentParser(description='Serve the private Den TV screen over HTTPS.')
    parser.add_argument('--lan', action='store_true', help='Use the configured LAN address and peers.')
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        folder = Path(os.environ['LOCALAPPDATA']) / 'Den' / 'FireTV'
        config = json.loads((folder / 'config.json').read_text(encoding='utf-8-sig'))
        relay = Relay(config, BOOKMARK.read_text(encoding='utf-8-sig').strip(), args.lan)
        uvicorn.run(relay, host=relay.host, port=relay.port, ssl_certfile=folder / 'tls.crt',
                    ssl_keyfile=folder / 'tls.key', ssl_ciphers='ECDHE+AESGCM:ECDHE+CHACHA20',
                    http='h11', ws='none', lifespan='off', workers=1, limit_concurrency=16,
                    proxy_headers=False, access_log=False, log_config=None, server_header=False)
    except (OSError, ValueError, KeyError, RecursionError, SystemExit):
        print('Check Fire TV configuration, Den bookmark, TLS files and listener availability.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
