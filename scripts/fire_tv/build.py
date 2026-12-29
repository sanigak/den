"""Build private Den TV APKs using local Android tools. DOC: fire_tv#build"""
import argparse
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

if __package__:
    from .relay import listener, private_address
else:
    from relay import listener, private_address


HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / '.local/fire-tv/tools'
PEM = serialization.Encoding.PEM


def certificates(folder, host):
    now = datetime.now(timezone.utc)
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Den TV private relay')])
    authority = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    base = (x509.CertificateBuilder().issuer_name(issuer).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1825))
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(authority.public_key()), False))
    ca = (base.subject_name(issuer).public_key(authority.public_key()).serial_number(x509.random_serial_number())
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(authority.public_key()), False)
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
          .sign(authority, hashes.SHA256()))
    names = [x509.IPAddress(IPv4Address(value)) for value in (host, '127.0.0.1')]
    leaf = (base.subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), True)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.SubjectAlternativeName(names), False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(authority, hashes.SHA256()))
    (folder / 'relay_ca.crt').write_bytes(ca.public_bytes(PEM))
    (folder / 'tls.crt').write_bytes(leaf.public_bytes(PEM))
    (folder / 'tls.key').write_bytes(key.private_bytes(
        PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def prepare(folder, host, peers):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(path.is_symlink() or path.is_junction() for path in (folder, folder.parent)):
        raise ValueError('Choose a private local directory.')
    path = folder / 'config.json'
    if path.exists():
        config = json.loads(path.read_text(encoding='utf-8'))
        listener(config, True)
        if config['host'] != host or sorted(config['peers']) != sorted(peers):
            raise ValueError('Network changed. Follow the address change procedure in docs/fire_tv.md.')
        return config
    config = dict(host=host, port=8767, peers=peers, token=secrets.token_hex(32))
    listener(config, True)
    if host in peers or len(set(peers)) != len(peers):
        raise ValueError('Supply distinct PC and Fire TV addresses.')
    certificates(folder, host)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(config, stream)
    return config


def build(folder, config, jdk, tools, platform, temporary):
    host, port, _, token = listener(config, not temporary)
    apk = folder / ('DenTV-preview.apk' if temporary else 'DenTV.apk')
    password = folder / 'signing.pass'
    store = folder / 'signing.p12'
    if not password.exists() and not store.exists():
        with password.open('x', encoding='ascii') as stream:
            stream.write(secrets.token_hex(32))
    if not store.exists():
        subprocess.run([jdk / 'bin/keytool.exe', '-genkeypair', '-alias', 'den', '-keystore', store,
                        '-storetype', 'PKCS12', '-storepass:file', password, '-keyalg', 'RSA',
                        '-keysize', '3072', '-validity', '10000', '-dname', 'CN=Den TV'], check=True)
    with tempfile.TemporaryDirectory(dir=folder) as directory:
        root = Path(directory)

        def run(*args):
            subprocess.run(args, cwd=root, check=True)

        java = jdk / 'bin/java.exe'
        signer = tools / 'lib/apksigner.jar'
        shutil.copytree(HERE / 'res', root / 'res')
        (root / 'res/raw').mkdir()
        shutil.copyfile(folder / 'relay_ca.crt', root / 'res/raw/relay_ca.crt')
        probe = (HERE / 'assets/screen.js').read_text(encoding='utf-8')
        (root / 'Channel.java').write_text(
            'package org.den.tv;\nfinal class Channel {\n'
            f' static final String ORIGIN = "https://{host}:{port}";\n'
            f' static final String TOKEN = "{token}";\n'
            f' static final String PROBE = {json.dumps(probe)};\n'
            f' static final boolean TEMPORARY = {str(temporary).lower()};\n'
            '}\n', encoding='utf-8')
        run(tools / 'aapt2.exe', 'compile', '--dir', 'res', '-o', 'res.zip')
        run(tools / 'aapt2.exe', 'link', '-I', platform, '--manifest', HERE / 'AndroidManifest.xml',
            '-o', 'base.apk', 'res.zip')
        (root / 'classes').mkdir()
        run(jdk / 'bin/javac.exe', '--release', '8', '-encoding', 'UTF-8', '-classpath', platform,
            '-d', 'classes', 'Channel.java', *sorted((HERE / 'src').glob('*.java')))
        run(java, '-cp', tools / 'lib/d8.jar', 'com.android.tools.r8.D8', '--min-api', '28',
            '--lib', platform, '--output', '.', *sorted((root / 'classes').rglob('*.class')))
        with zipfile.ZipFile(root / 'base.apk', 'a') as archive:
            archive.write(root / 'classes.dex', 'classes.dex', compress_type=zipfile.ZIP_DEFLATED)
        run(tools / 'zipalign.exe', '4', 'base.apk', 'aligned.apk')
        run(java, '-jar', signer, 'sign', '--ks', store, '--ks-pass', 'file:' + str(password),
            '--v4-signing-enabled', 'false', '--out', 'signed.apk', 'aligned.apk')
        run(java, '-jar', signer, 'verify', '--verbose', 'signed.apk')
        (root / 'signed.apk').replace(apk)
    print(f'Built private {apk.name}. Keep it outside source control.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host', type=private_address)
    parser.add_argument('peers', nargs='+', type=private_address)
    parser.add_argument('--preview', action='store_true', help='Build an ADB loopback preview only.')
    parser.add_argument('--jdk', type=Path, default=next(TOOLS.glob('jdk-17*'), None))
    parser.add_argument('--tools', type=Path, default=TOOLS / 'android-15')
    parser.add_argument('--platform', type=Path, default=TOOLS / 'android-35/android.jar')
    args = parser.parse_args()
    if not args.jdk:
        parser.error('Provide a JDK with --jdk.')
    folder = Path(os.environ['LOCALAPPDATA']) / 'Den' / 'FireTV'
    config = prepare(folder, args.host, args.peers)
    build(folder, config, args.jdk.resolve(), args.tools.resolve(), args.platform.resolve(), args.preview)


if __name__ == '__main__':
    main()
