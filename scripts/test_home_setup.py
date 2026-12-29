"""DOC: deployment#first-home-administrator"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / 'infonet'))
from deploy import home_setup as setup


ORIGIN = 'https://host.example.ts.net'
NODE = 'synthetic-1'
LOGIN = 'admin@example.invalid'
ADDRESS = '100.64.0.42'
VIEW = ('<h1>Home Control</h1><details class="hc-device"><summary>Device information</summary>'
        f'<p>Use this ID.</p><code>{NODE}</code></details>')
BRIDGE = {'origin': 'https://192.168.50.42', 'fingerprint': 'ca' * 32, 'key': 'example',
          'lights': {'one': '00000000-0000-4000-8000-000000000001'}, 'scenes': {}, 'sensors': {}}


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()
        self.enterContext(patch.object(setup, 'ROOT', self.root))
        self.enterContext(patch.object(setup, 'HTTPSConnection', side_effect=AssertionError))
        self.enterContext(patch('myapp.hue_bridge._connection', side_effect=AssertionError))
        self.status = {'BackendState': 'Running', 'User': {'3': {'LoginName': LOGIN}},
                       'Self': {'DNSName': ORIGIN[8:] + '.', 'InNetworkMap': True, 'ID': NODE,
                                'UserID': 3, 'TailscaleIPs': [ADDRESS]}}
        self.registry = {'version': 1, 'generated_at': 1000,
                         'devices': [{'id': NODE, 'login': LOGIN, 'addresses': [ADDRESS]}]}
        self.page = self.enterContext(patch.object(setup, 'get_page', return_value=VIEW))

    def test_tailscale_dashboard_and_registered_identity_must_match(self):
        self.assertEqual(setup.identity(ORIGIN, self.status, self.registry, 1000), (ORIGIN[8:], NODE))
        self.page.assert_called_once_with(ORIGIN[8:], '/control/')
        for obj, change in [(self.registry, {'generated_at': 699}),
                            (self.registry, {'devices': self.registry['devices'] * 2}),
                            (self.status['Self'], {'Tags': ['example']}),
                            (self.status['Self'], {'DNSName': 'elsewhere.example.ts.net.'}),
                            (self.status['Self'], {'TailscaleIPs': ['100.64.0.1']}),
                            (self.registry['devices'][0], {'login': 'other@example.invalid'})]:
            with patch.dict(obj, change), self.assertRaises(ValueError):
                setup.identity(ORIGIN, self.status, self.registry, 1000)
        for body in (VIEW.replace(NODE, 'other'), VIEW * 2, '<h1>Home Control</h1>'):
            self.page.return_value = body
            with self.assertRaises(ValueError):
                setup.identity(ORIGIN, self.status, self.registry, 1000)

    def test_no_overwrites_or_broader_scope(self):
        for key in setup.CONTROLLERS + ('home_admin_nodes',):
            with self.assertRaises(ValueError):
                setup.configure({key: ['other']}, NODE, None)
        for changes in ({'lights': {}}, {'sensors': BRIDGE['lights']}, {'scenes': BRIDGE['lights']},
                        {'fingerprint': ''}, {'origin': 'https://example.invalid'}):
            with self.assertRaises(ValueError):
                setup.configure({}, NODE, {'hue_bridge': {**BRIDGE, **changes}})

    def test_duplicate_and_oversized_documents(self):
        path = self.root / 'example'
        path.write_bytes(b'{"nested":{"value":1,"value":2}}')
        for limit in (5, 100):
            with self.assertRaises(ValueError):
                setup.document(path, limit)

    def create_database(self):
        (self.root / 'data').mkdir()
        self.database = self.root / 'data/db.sqlite3'
        self.db = sqlite3.connect(self.database)
        self.addCleanup(self.db.close)
        self.db.executescript('''
            CREATE TABLE myapp_homerule (id INTEGER);
            CREATE TABLE myapp_homeevent (status TEXT);
            CREATE TABLE myapp_homestate (id INTEGER, worker_seen TEXT);
            CREATE TABLE myapp_homelight (key TEXT, observed TEXT, is_on INTEGER);
        ''')

    def test_no_automation_or_pending_commands(self):
        self.create_database()
        for table, value in [('myapp_homerule', 1), ('myapp_homeevent', 'queued'), ('myapp_homeevent', 'sending')]:
            with self.db:
                self.db.execute(f'INSERT INTO {table} VALUES (?)', (value,))
            with self.assertRaises(ValueError):
                setup.observations(self.database)
            with self.db:
                self.db.execute(f'DELETE FROM {table}')

    def test_prepare_and_verify_new_readings(self):
        self.create_database()
        original = {'django_secret': 'synthetic', 'extra': {'nested': ['untouched']}}
        secret = self.root / 'secrets.json'
        secret.write_text(json.dumps(original), encoding='utf-8-sig')
        selection = self.root / 'selection'
        selection.write_text(json.dumps({'hue_bridge': BRIDGE}), encoding='utf-8')
        self.enterContext(patch.object(setup, 'identify', return_value=(ORIGIN[8:], NODE)))
        candidate = self.root / 'candidate'
        setup.prepare(candidate, None)
        self.assertEqual(setup.document(candidate), dict(original, home_admin_nodes=[NODE]))
        with self.assertRaises(FileExistsError):
            setup.prepare(candidate, selection)
        setup.verify(0)
        candidate.unlink()
        setup.prepare(candidate, selection)
        self.assertEqual(setup.document(secret), original)
        self.assertEqual(setup.document(candidate), dict(original, home_admin_nodes=[NODE], hue_bridge=BRIDGE))
        candidate.replace(secret)
        now = datetime.now(timezone.utc)
        since = int(now.timestamp())
        self.page.return_value = '<h1>Den Admin</h1><strong>Hue Bridge</strong><p>Routine worker checked in at 1.</p>'
        with self.assertRaises(ValueError):
            setup.verify(since)
        with self.db:
            self.db.execute('INSERT INTO myapp_homestate VALUES (1,?)', (now.isoformat(),))
            self.db.execute("INSERT INTO myapp_homelight VALUES ('one','2000-01-01',1)")
        with self.assertRaises(ValueError):
            setup.verify(since)
        with self.db:
            self.db.execute('UPDATE myapp_homelight SET observed=?', (now.isoformat(),))
        setup.verify(since)
        self.page.assert_called_once_with(ORIGIN[8:], '/control/admin/')

    @unittest.skipUnless(sys.platform == 'win32', 'Windows ACLs and atomic replacement')
    def test_powershell_rollback_in_isolated_directory(self):
        folder = self.root / 'isolated'
        folder.mkdir(mode=0o700)
        (folder / 'original').write_bytes(b'before')
        (folder / 'pending').write_bytes(b'after')
        script = r'''
        $ErrorActionPreference = 'Stop'
        . .\deploy\enable-home.ps1
        $folder = [Console]::ReadLine()
        $secret = Join-Path $folder 'original'
        $pending = Join-Path $folder 'pending'
        $protected = Get-Acl -LiteralPath $secret
        $protected.SetAccessRuleProtection($true, $true)
        Set-Acl -LiteralPath $secret -AclObject $protected
        Set-Acl -LiteralPath $pending -AclObject (Get-Acl -LiteralPath $secret)
        $owners = @('S-1-5-18', 'S-1-5-32-544', [Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
        Assert-DenRestricted $folder $owners
        Assert-DenRestricted $secret $owners -Protected
        $original = (Get-FileHash -LiteralPath $secret).Hash
        $acl = (Get-Acl -LiteralPath $secret).Sddl
        $checks = [Collections.Generic.List[long]]::new()
        $starts = [Collections.Generic.List[int]]::new()
        try {
            Set-DenHomeSettings $secret $pending $original { $starts.Add(1) } {
                param($when)
                $checks.Add($when)
                if ($when) { throw 'Synthetic failure.' }
            }
            throw 'Expected rollback.'
        } catch {
            if ($_.Exception.Message -notmatch 'Original settings and service restored') { throw }
        }
        if ($checks.Count -ne 2 -or $checks[1] -ne 0 -or $starts.Count -ne 2) { throw 'Recovery check.' }
        if ((Get-FileHash -LiteralPath $secret).Hash -ne $original -or
            (Get-Acl -LiteralPath $secret).Sddl -cne $acl) { throw 'Rollback mismatch.' }
        [IO.File]::WriteAllText($pending, 'changed')
        Set-Acl -LiteralPath $pending -AclObject (Get-Acl -LiteralPath $secret)
        Set-DenHomeSettings $secret $pending $original { $starts.Add(1) } { param($when) $checks.Add($when) }
        if ([IO.File]::ReadAllText($secret) -ne 'changed' -or $checks.Count -ne 3 -or
            $starts.Count -ne 3 -or (Test-Path ($pending+'.previous'))) { throw 'Install mismatch.' }
        '''
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy',
                                 'RemoteSigned', '-Command', script],
                                env={k: v for k, v in os.environ.items() if k.upper() != 'PSMODULEPATH'},
                                cwd=SOURCE, input=str(folder) + '\n', text=True, capture_output=True,
                                timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
