"""DOC: fire_tv#build"""
from pathlib import Path
import ssl
import tempfile
import unittest

if __package__:
    from . import build
else:
    import build


class PrivateBuildTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'FireTV'
        self.host = '192.168.50.10'
        self.peers = ['192.168.50.11', '192.168.50.12']

    def test_rebuild_preserves_credentials_and_rejects_network_changes(self):
        config = build.prepare(self.folder, self.host, self.peers)
        original = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        self.assertEqual(config, build.prepare(self.folder, self.host, self.peers[::-1]))
        for host, peers in [('192.168.50.15', self.peers), (self.host, self.peers[:1])]:
            with self.assertRaises(ValueError):
                build.prepare(self.folder, host, peers)
        self.assertEqual(original, {p.name: p.read_bytes() for p in self.folder.iterdir()})

    def test_tls_accepts_only_intended_addresses(self):
        build.prepare(self.folder, self.host, self.peers)
        server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.load_cert_chain(self.folder / 'tls.crt', self.folder / 'tls.key')
        client = ssl.create_default_context(cafile=str(self.folder / 'relay_ca.crt'))
        client.verify_flags |= ssl.VERIFY_X509_STRICT

        def handshake(name):
            inbound, outbound = ssl.MemoryBIO(), ssl.MemoryBIO()
            viewer = client.wrap_bio(inbound, outbound, server_hostname=name)
            relay = server.wrap_bio(outbound, inbound, server_side=True)
            for _ in range(10):
                for side in viewer, relay:
                    try:
                        side.do_handshake()
                    except ssl.SSLWantReadError:
                        pass
                if viewer.version() and relay.version():
                    return
            self.fail('TLS handshake stalled')

        handshake(self.host)
        handshake('127.0.0.1')
        with self.assertRaises(ssl.SSLCertVerificationError):
            handshake(self.peers[0])
