"""DOC: household_projects#completion-records"""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from runpy import run_path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from .models import HouseholdProject
from .test_comments import identity_map, person_headers


class CompletionTests(TestCase):
    def setUp(self):
        devices = tempfile.TemporaryDirectory()
        self.addCleanup(devices.cleanup)
        path = Path(devices.name) / 'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(self.settings(DEN_DEVICE_MAP_FILE=str(path)))
        self.project = HouseholdProject.objects.create(name='Fix the tap', assignees=['Sam'])

    def mark(self, state, person='alex'):
        response = self.client.post(f'/projects/{self.project.pk}/completion/', {
            'is_completed': state, 'completed_by': 'Forged', 'completed_at': '1900-01-01',
        }, secure=True, **person_headers(person))
        self.assertEqual(response.status_code, 302)
        self.project.refresh_from_db()
        return self.project.completed_at, self.project.completed_by

    def test_only_changes_of_state_set_and_clear_server_metadata(self):
        first = datetime(2026, 9, 10, 13, 30, tzinfo=timezone.utc)
        with patch('django.utils.timezone.now', return_value=first):
            self.assertEqual(self.mark('true'), (first, 'Alex'))
        self.assertEqual(self.mark('true', 'sam'), (first, 'Alex'))
        self.assertEqual(self.mark('false'), (None, ''))
        second = datetime(2026, 9, 12, 9, tzinfo=timezone.utc)
        with patch('django.utils.timezone.now', return_value=second):
            self.assertEqual(self.mark('true', 'sam'), (second, 'Sam'))

    def test_lan_completion_has_time_but_no_claimed_or_assigned_owner(self):
        with self.settings(DEN_ENV='lan'):
            instant, name = self.mark('true')
        self.assertIsNotNone(instant)
        self.assertEqual(name, '')
        self.assertEqual(self.mark('true'), (instant, ''))

    def test_legacy_completed_project_stays_undated_on_retry(self):
        HouseholdProject.objects.update(is_completed=True)
        self.assertEqual(self.mark('true'), (None, ''))


class CompletionMigrationTests(SimpleTestCase):
    def test_older_backup_matches_after_upgrade_without_inventing_completion_data(self):
        fingerprint = run_path(str(settings.BASE_DIR.parent / 'deploy/maintenance.py'))['fingerprint']
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, DEN_DATA_DIR=directory, DEN_ENV='development', DEN_AI_ENABLED='0')
            manage = [sys.executable, '-B', str(settings.BASE_DIR / 'manage.py'), 'migrate', 'myapp']
            subprocess.run(manage + ['0019', '--noinput'], env=env, check=True, capture_output=True)
            path = Path(directory) / 'db.sqlite3'
            with closing(sqlite3.connect(path)) as db:
                db.execute("INSERT INTO myapp_householdproject "
                           "(name,description,project_type,urgency,is_completed,created_at,assignees) "
                           "VALUES ('Paint', '', 'other', 2, 1, CURRENT_TIMESTAMP, '[]')")
                db.commit()
            before = fingerprint(path)
            subprocess.run(manage + ['0020', '--noinput'], env=env, check=True, capture_output=True)
            self.assertEqual(before, fingerprint(path))
            with closing(sqlite3.connect(path)) as db:
                status = db.execute('SELECT is_completed, completed_at, completed_by FROM myapp_householdproject')
                self.assertEqual(status.fetchone(), (1, None, ''))
                db.execute("UPDATE myapp_householdproject SET completed_at=CURRENT_TIMESTAMP, completed_by='Alex'")
                db.commit()
            self.assertNotEqual(before, fingerprint(path))
