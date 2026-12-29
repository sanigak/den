"""Synthetic Fire TV responses only. Never use an actual ADB server."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.fire_tv import device


IP = "192.168.10.2"
ORIGINAL = {
    "screensaver_components": "org.example/.Original",
    "screensaver_default_component": "null",
    "screensaver_enabled": "0",
    "ambient_experience_enabled": "1",
    "amazon_ambient_enabled": "null",
}


class MockFireTV(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=folder))
        self.folder = Path(folder) / "Den" / "FireTV"
        self.enterContext(patch.object(subprocess, "run", self.run_adb))
        self.enterContext(patch.object(device.time, "sleep"))
        self.device_id = "abcdef0123456789"
        self.model = "AFTDEMO"
        self.features = ""
        self.settings = ORIGINAL.copy()
        self.writes = []
        self.commands = []
        self.log = "I/DenScreen( 234): ready\n"
        self.message = "ready"
        self.pid = "234"
        self.refuse = None
        self.swap = False
        self.ignores_sleep = False

    def run_adb(self, command, **kwargs):
        self.assertTrue(kwargs["check"])
        self.assertGreater(kwargs["timeout"], 0)
        self.assertEqual(command[0], device.ADB)
        if command[1] == "connect":
            self.assertEqual(command[2:], [IP + ":5555"])
            return subprocess.CompletedProcess(command, 0, stdout="connected\n")
        self.assertEqual(command[1:3], ["-s", IP + ":5555"])
        args = command[3:]
        self.commands.append(args)
        return subprocess.CompletedProcess(command, 0, stdout=self.respond(args) + "\n")

    def respond(self, args):
        match args:
            case ["get-state"]:
                return "device"
            case ["shell", "getprop", "ro.product.model"]:
                return self.model
            case ["shell", "getprop", "ro.build.version.sdk"]:
                return "30"
            case ["shell", "pm", "list", "features"]:
                return self.features
            case ["shell", "settings", "get", "secure", "android_id"]:
                return self.device_id
            case ["shell", "settings", "get", _, key]:
                return self.settings.get(key, "null")
            case ["shell", "settings", op, "secure", key, *values]:
                self.assertIn(op, ("put", "delete"))
                self.assertIn(key, {*device.ALLOWED, "sleep_timeout"})
                pattern = "*.sleep.json" if key == "sleep_timeout" else "*.json"
                self.assertTrue(any(self.folder.glob(pattern)))
                self.writes.append(key)
                if key != self.refuse:
                    self.settings[key] = values[0] if op == "put" else "null"
                if self.swap:
                    self.device_id = "1111222233334444"
                return ""
            case ["shell", "dumpsys", "power"]:
                timeout = self.settings.get("sleep_timeout", "null")
                if self.ignores_sleep or timeout == "null":
                    timeout = "1200000"
                return f"Sleep timeout: {-1 if timeout == '0' else timeout} ms"
            case ["shell", "dumpsys", "dreams"]:
                return "mCurrentDreamName=ComponentInfo{org.den.tv/.DenDream}"
            case ["install", "-r", apk]:
                self.assertEqual(Path(apk), self.folder / "DenTV.apk")
                return "Success"
            case ["shell", "am", "force-stop", "org.den.tv"]:
                return ""
            case ["shell", "log", "-p", "i", "-t", "DenScreen", marker]:
                self.log += f"I/DenScreen( 123): {marker}\n"
                return ""
            case ["shell", "am", "start", "-W", "-n", "org.den.tv/.Preview", *extras]:
                self.assertIn(extras, ([], ["--ez", "exitWhenReady", "true"]))
                self.log += f"I/DenScreen( {self.pid}): {self.message}\n"
                return "Status: ok"
            case ["logcat", "-b", "main", "-d", "-v", "brief", "-s", "DenScreen:I"]:
                return self.log
            case ["shell", "pidof", "org.den.tv"]:
                return "234"
            case _:
                self.fail("Unexpected ADB operation")

    def invoke(self, action, *options, expected=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = device.main([action, IP, *options])
        self.assertEqual(result, expected, output.getvalue())
        self.assertNotIn(self.device_id, output.getvalue())
        self.assertNotIn(IP, output.getvalue())
        return output.getvalue()

    def test_reject_non_lan_and_bad_options_before_adb(self):
        for args in (["connect", "127.0.0.1"], ["connect", "8.8.8.8"], ["connect", "localhost"],
                     ["connect", "::1"], ["preview", IP, "--disable-ambient"], ["restore", IP, "--apk", "bad"]):
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                device.main(args)
        self.assertEqual(self.commands, [])

    def test_connect_requires_fire_tv_and_stable_id(self):
        self.model = "other"
        self.invoke("connect", expected=1)
        self.features = "feature:amazon.hardware.fire_tv"
        self.invoke("connect")
        self.device_id = "null"
        self.invoke("connect", expected=1)

    def test_status_and_install_preview_only(self):
        self.assertIn("Active Den dream confirmed", self.invoke("status"))
        self.folder.mkdir(parents=True)
        (self.folder / "DenTV.apk").touch()
        self.assertIn("Live Den TV preview confirmed", self.invoke("install"))
        self.assertFalse(any("exitWhenReady" in cmd for cmd in self.commands))
        self.assertFalse(self.writes)

    def test_stale_ready_wrong_process_and_preview_only_mode(self):
        for self.pid, self.message in [("234", "preview"), ("456", "ready")]:
            with patch.object(device.time, "monotonic", side_effect=[0, 1, 46]):
                self.invoke("enable", expected=1)
        self.assertFalse(self.writes)
        self.assertFalse(self.folder.exists())

    def test_repeat_enable_and_restore(self):
        self.invoke("enable")
        self.assertTrue(any("exitWhenReady" in cmd for cmd in self.commands))
        self.assertEqual(self.settings, ORIGINAL | device.STANDARD)
        backup, = self.folder.glob("*.json")
        saved = backup.read_text()
        self.assertNotIn(self.device_id, saved)
        self.assertNotIn(IP, saved)
        self.invoke("enable")
        self.invoke("enable", "--disable-ambient", expected=1)
        self.assertEqual(backup.read_text(), saved)
        self.assertEqual(self.writes, list(device.STANDARD))
        self.invoke("restore")
        self.assertEqual(self.settings, ORIGINAL)
        self.assertFalse(backup.exists())

    def test_ambient_is_explicit_and_restores_missing_key(self):
        self.invoke("enable", "--disable-ambient")
        self.assertEqual(self.settings, device.ALLOWED)
        self.invoke("restore")
        self.assertEqual(self.settings, ORIGINAL)

    def test_keep_awake_is_reversible_without_restarting_den(self):
        self.settings["sleep_timeout"] = "840000"
        self.invoke("enable")
        original, = self.folder.glob("*.json")
        saved = original.read_bytes()
        self.writes.clear()
        self.commands.clear()
        self.invoke("keep-awake")
        self.invoke("keep-awake")
        self.assertEqual(self.settings["sleep_timeout"], "0")
        backup, = self.folder.glob("*.sleep.json")
        self.assertEqual(json.loads(backup.read_text())["original"], {"sleep_timeout": "840000"})
        self.invoke("restore-sleep")
        self.assertEqual(self.settings, ORIGINAL | device.STANDARD | {"sleep_timeout": "840000"})
        self.assertEqual(self.writes, ["sleep_timeout", "sleep_timeout"])
        self.assertFalse(any(cmd[:2] == ["shell", "am"] for cmd in self.commands))
        self.assertFalse(backup.exists())
        self.assertEqual(original.read_bytes(), saved)

    def test_restore_recovers_absent_sleep_setting_and_ambient(self):
        self.invoke("enable", "--disable-ambient")
        self.invoke("keep-awake")
        self.invoke("restore")
        self.assertEqual(self.settings, ORIGINAL | {"sleep_timeout": "null"})
        self.assertFalse(any(self.folder.glob("*.json")))

    def test_keep_awake_requires_own_setup_and_selected_den(self):
        self.invoke("enable")
        self.writes.clear()
        self.settings["screensaver_components"] = ORIGINAL["screensaver_components"]
        self.invoke("keep-awake", expected=1)
        self.settings.update(device.STANDARD)
        self.device_id = "1111222233334444"
        self.invoke("keep-awake", expected=1)
        self.assertFalse(self.writes)

    def test_full_restore_checks_both_profiles_before_writing(self):
        self.settings["sleep_timeout"] = "840000"
        self.invoke("enable")
        self.invoke("keep-awake")
        self.writes.clear()
        self.settings["screensaver_components"] = "org.example/.Another"
        self.invoke("restore", expected=1)
        self.settings.update(device.STANDARD)
        self.settings["sleep_timeout"] = "600000"
        self.invoke("restore", expected=1)
        self.assertFalse(self.writes)
        self.assertEqual(len(list(self.folder.glob("*.json"))), 2)
        self.settings["sleep_timeout"] = "0"
        self.invoke("restore")
        self.assertEqual(self.settings, ORIGINAL | {"sleep_timeout": "840000"})

    def test_external_sleep_edit_or_invalid_backup_blocks_timer_writes(self):
        self.settings["sleep_timeout"] = "840000"
        self.invoke("enable")
        self.invoke("keep-awake")
        self.writes.clear()
        self.settings["sleep_timeout"] = "600000"
        self.invoke("keep-awake", expected=1)
        self.invoke("restore-sleep", expected=1)
        self.settings["sleep_timeout"] = "0"
        backup, = self.folder.glob("*.sleep.json")
        data = json.loads(backup.read_text())
        data["original"]["sleep_timeout"] = "bad input"
        backup.write_text(json.dumps(data))
        self.invoke("restore-sleep", expected=1)
        self.assertTrue(backup.exists())
        self.assertFalse(self.writes)

    def test_ignored_sleep_change_rolls_back_and_refused_restore_can_retry(self):
        self.settings["sleep_timeout"] = "1200000"
        self.invoke("enable")
        self.ignores_sleep = True
        self.invoke("keep-awake", expected=1)
        self.assertEqual(self.settings["sleep_timeout"], "1200000")
        backup, = self.folder.glob("*.sleep.json")
        self.ignores_sleep = False
        self.invoke("keep-awake")
        self.refuse = "sleep_timeout"
        self.invoke("restore-sleep", expected=1)
        self.assertTrue(backup.exists())
        self.refuse = None
        self.invoke("restore-sleep")
        self.assertEqual(self.settings["sleep_timeout"], "1200000")

    def test_refused_setting_rolls_back_and_restore_can_retry(self):
        self.refuse = "screensaver_enabled"
        self.invoke("enable", expected=1)
        self.assertEqual(self.settings, ORIGINAL)
        self.refuse = None
        self.invoke("enable")
        self.refuse = "screensaver_default_component"
        self.invoke("restore", expected=1)
        self.refuse = None
        self.invoke("restore")
        self.assertEqual(self.settings, ORIGINAL)

    def test_device_changed_during_setup(self):
        self.swap = True
        self.invoke("enable", expected=1)
        self.invoke("restore", expected=1)
        self.assertEqual(self.writes, ["screensaver_components"])

    def test_racing_restore_cannot_remove_backup(self):
        self.invoke("enable")
        original_update = device.Device._update

        def race(tv, path, restore, ambient):
            self.assertIn("lock backup", self.invoke("restore", expected=1))
            self.assertTrue(path.is_file())
            original_update(tv, path, restore, ambient)

        with patch.object(device.Device, "_update", race):
            self.invoke("enable")
        self.invoke("restore")
        self.assertEqual(self.settings, ORIGINAL)

    def test_unrelated_changes_and_corrupt_backup_block_restore(self):
        self.invoke("enable")
        self.writes.clear()
        self.settings["screensaver_components"] = "org.example/.Another"
        self.invoke("restore", expected=1)
        self.settings.update(device.STANDARD)
        backup, = self.folder.glob("*.json")
        data = json.loads(backup.read_text())
        data["original"]["screensaver_components"] = "bad input"
        backup.write_text(json.dumps(data))
        self.invoke("restore", expected=1)
        self.assertFalse(self.writes)
        self.assertTrue(backup.exists())

    def test_timeout_redacts_command_and_preserves_settings(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired(IP, 15)):
            self.invoke("enable", expected=1)
        self.assertFalse(self.writes)


if __name__ == "__main__":
    unittest.main()
