"""Install, check and reversibly select Den TV on one Fire OS device."""

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time


# DOC: fire_tv#setup
ADB = Path(__file__).resolve().parents[2] / ".local/fire-tv/tools/platform-tools/adb.exe"
PACKAGE = "org.den.tv"
DREAM = PACKAGE + "/org.den.tv.DenDream"
STANDARD = {
    "screensaver_components": DREAM,
    "screensaver_default_component": DREAM,
    "screensaver_enabled": "1",
}
AMBIENT = {"ambient_experience_enabled": "0", "amazon_ambient_enabled": "0"}
ALLOWED = STANDARD | AMBIENT
SLEEP = {"sleep_timeout": "0"}
SLEEP_ACTIONS = ("keep-awake", "restore-sleep")
COMPONENT = r"[A-Za-z0-9_.]+/[A-Za-z0-9_.]+"
LAN = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


class DeviceError(Exception):
    pass


def private_ip(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in network for network in LAN):
        raise argparse.ArgumentTypeError("Specify one private IPv4 address.")
    return str(address)


def validate(key, value):
    if key in SLEEP:
        pattern = r"-1|0|[1-9][0-9]{0,9}"
    else:
        pattern = rf"{COMPONENT}(,{COMPONENT})*" if ALLOWED[key] == DREAM else "[01]"
    if not isinstance(value, str) or (value != "null" and not re.fullmatch(pattern, value)):
        raise DeviceError(f"Unexpected setting for {key}.")
    if key in SLEEP and value != "null" and int(value) > 2147483647:
        raise DeviceError(f"Unexpected setting for {key}.")
    return value


def load_backup(path, digest, profiles):
    backup = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(backup, dict) or backup.get("device") != digest:
        raise DeviceError("Wrong device backup.")
    original = backup.get("original")
    if not isinstance(original, dict) or original.keys() not in profiles:
        raise DeviceError("Invalid settings backup.")
    for key, old in original.items():
        validate(key, old)
    return original


class Device:
    def __init__(self, adb, address):
        self.adb = adb
        self.target = private_ip(address) + ":5555"

    def run(self, *args, timeout=15):
        selector = [] if args[0] == "connect" else ["-s", self.target]
        try:
            result = subprocess.run(
                [self.adb, *selector, *args], capture_output=True, timeout=timeout,
                check=True, encoding="utf-8", errors="replace",
            )
        except (OSError, subprocess.SubprocessError):
            raise DeviceError(f"ADB {args[0]} failed. Check the tool, connection and TV approval.") from None
        return result.stdout.strip()

    def shell(self, *args):
        return self.run("shell", *args)

    def identity(self):
        model = self.shell("getprop", "ro.product.model")
        device_id = self.shell("settings", "get", "secure", "android_id")
        if not re.fullmatch(r"AFT[A-Za-z0-9_-]+", model):
            if "feature:amazon.hardware.fire_tv" not in self.shell("pm", "list", "features").splitlines():
                raise DeviceError("Expected an Amazon Fire TV model or feature.")
            model = "Fire TV"
        if not re.fullmatch("[0-9a-fA-F]{8,16}", device_id) or not int(device_id, 16):
            raise DeviceError("No stable device identifier.")
        return model, hashlib.sha256(f"{model}:{device_id}".encode()).hexdigest()

    def connect(self):
        self.run("connect", self.target)
        if self.run("get-state") != "device":
            raise DeviceError("Approve the connection on the TV and retry.")
        self.model, self.digest = self.identity()
        sdk = self.shell("getprop", "ro.build.version.sdk")
        print(f"Connected to {self.model}, Android API {sdk if sdk.isdecimal() else 'unknown'}.")

    def check_identity(self):
        if self.identity()[1] != self.digest:
            raise DeviceError("Device changed. Reconnect to the original device.")

    def effective_sleep(self):
        power = self.shell("dumpsys", "power")
        match = re.search(r"^\s*Sleep timeout:\s*(-?[0-9]+) ms\s*$", power, re.M)
        return match[1] if match else "unknown"

    def status(self):
        for key in ALLOWED:
            value = self.read(key)
            if ALLOWED[key] == DREAM and value not in ("null", DREAM):
                value = "other"
            print(f"{key} = {value}")
        for group, key in (("system", "screen_off_timeout"), ("secure", "contextual_screen_off_timeout"),
                           ("secure", "sleep_timeout"), ("global", "stay_on_while_plugged_in")):
            value = self.shell("settings", "get", group, key)
            print(f"{key} = {value if value.isdecimal() or value == '-1' else 'unknown'}")
        print(f"Effective sleep timeout (ms) = {self.effective_sleep()}")
        dreams = self.shell("dumpsys", "dreams")
        active = re.search(r"mCurrentDream(?:Name)?=.*org\.den\.tv/(?:org\.den\.tv)?\.DenDream\b", dreams)
        print("Active Den dream confirmed." if active else "Active Den dream unconfirmed.")

    def install(self, apk):
        if not apk.is_file():
            raise DeviceError("Build the APK first or supply --apk.")
        self.check_identity()
        if "Success" not in self.run("install", "-r", str(apk.resolve()), timeout=120).splitlines():
            raise DeviceError("APK installation failed.")

    def preview(self, exit_when_ready=False):
        self.check_identity()
        self.shell("am", "force-stop", PACKAGE)
        marker = "preview-" + secrets.token_hex(16)
        self.shell("log", "-p", "i", "-t", "DenScreen", marker)
        extras = ("--ez", "exitWhenReady", "true") if exit_when_ready else ()
        started = self.shell("am", "start", "-W", "-n", PACKAGE + "/.Preview", *extras)
        if "Status: ok" not in started.splitlines():
            raise DeviceError("Preview could not launch. Check that Den TV is installed.")
        pid = self.shell("pidof", PACKAGE)
        if not pid.isdecimal():
            raise DeviceError("Could not identify the preview process.")
        event = re.compile(rf"^I/DenScreen\(\s*{pid}\): (ready|preview)$", re.M)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            log = self.run("logcat", "-b", "main", "-d", "-v", "brief", "-s", "DenScreen:I")
            _, found, recent = log.rpartition(marker)
            if found and (match := event.search(recent)):
                if match[1] == "preview":
                    raise DeviceError("Install a permanent Den TV build before enabling the screensaver.")
                self.check_identity()
                print("Live Den TV preview confirmed.")
                return
            time.sleep(1)
        raise DeviceError("Live preview unconfirmed. Check the Den connection and the TV screen.")

    def read(self, key):
        return validate(key, self.shell("settings", "get", "secure", key))

    def write(self, key, value):
        self.check_identity()
        if value == "null":
            self.shell("settings", "delete", "secure", key)
        else:
            self.shell("settings", "put", "secure", key, validate(key, value))
        if self.read(key) != value:
            raise DeviceError(f"Could not verify {key}.")

    def configure(self, folder, *, restore=False, ambient=False, sleep_action=None):
        if sleep_action is not None and (sleep_action not in SLEEP_ACTIONS or restore or ambient):
            raise DeviceError("Choose a single sleep action.")
        if not restore and not sleep_action:
            self.preview(exit_when_ready=True)
        if folder.parent.is_symlink() or folder.parent.is_junction():
            raise DeviceError("Unexpected link at backup location.")
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = folder / f"{self.digest}.json"
        lock = path.with_suffix(".lock")
        if (folder.is_symlink() or folder.is_junction() or path.is_symlink() or lock.is_symlink()
                or path.with_suffix(".sleep.json").is_symlink()):
            raise DeviceError("Unexpected link at backup location.")
        with lock.open("a+b") as handle:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise DeviceError("Could not lock backup. Wait for other setup commands to finish.") from None
            if sleep_action:
                self._sleep(path, restore=sleep_action == "restore-sleep")
            else:
                self._update(path, restore, ambient)

    def _save(self, path, original):
        self.check_identity()
        with path.open("x", encoding="utf-8") as stream:
            json.dump({"device": self.digest, "original": original}, stream)
            stream.flush()
            os.fsync(stream.fileno())

    # DOC: fire_tv#continuous-display
    def _sleep(self, path, *, restore):
        self.check_identity()
        timer = path.with_suffix(".sleep.json")
        if not restore:
            if not path.is_file():
                raise DeviceError("Enable the Den TV screensaver first.")
            load_backup(path, self.digest, (STANDARD.keys(), ALLOWED.keys()))
            if any(self.read(key) != value for key, value in STANDARD.items()):
                raise DeviceError("Den TV must be the selected screensaver.")
        if timer.exists():
            original = load_backup(timer, self.digest, (SLEEP.keys(),))
        elif restore:
            raise DeviceError("No saved sleep timer for this display.")
        else:
            original = {"sleep_timeout": self.read("sleep_timeout")}
            self._save(timer, original)

        self._apply(original, SLEEP, restore)
        if restore:
            timer.unlink()
            print("Original idle sleep setting restored.")
        else:
            print("Device-wide idle sleep disabled. Effective sleep timeout = -1 ms.")

    def _update(self, path, restore, ambient):
        desired = ALLOWED if ambient else STANDARD
        self.check_identity()
        if path.exists():
            original = load_backup(path, self.digest, (STANDARD.keys(), ALLOWED.keys()))
            if not restore and original.keys() != desired.keys():
                raise DeviceError("Restore the current settings before switching Ambient profiles.")
        elif restore:
            raise DeviceError("No backup for this device.")
        else:
            original = {key: self.read(key) for key in desired}
            if any(PACKAGE + "/" in value for value in original.values()):
                raise DeviceError("Den TV already selected without a matching backup.")
            self._save(path, original)

        if restore:
            desired = {key: ALLOWED[key] for key in original}
            if path.with_suffix(".sleep.json").exists():
                self._current(original, desired)
                self._sleep(path, restore=True)
        self._apply(original, desired, restore)
        if restore:
            path.unlink()
            print("Original settings restored. Den TV remains installed.")
        else:
            print("Den TV selected. Check natural idle activation from Home and remote exit.")
        if "amazon_ambient_enabled" in original:
            print("Ambient changes may require a manual restart.")

    def _current(self, original, desired):
        before = {key: self.read(key) for key in original}
        if any(value not in (original[key], desired[key]) for key, value in before.items()):
            raise DeviceError("Settings changed outside Den. Check the device and remaining backups.")
        return before

    def _apply(self, original, desired, restore):
        target = original if restore else desired
        before = self._current(original, desired)
        changes = []
        try:
            for key, value in target.items():
                if before[key] != value:
                    changes.append(key)
                    self.write(key, value)
            self.check_identity()
            if any(self.read(key) != value for key, value in target.items()):
                raise DeviceError("Settings did not persist.")
            if desired == SLEEP and not restore:
                for _ in range(5):
                    if self.effective_sleep() == "-1":
                        break
                    time.sleep(0.4)
                else:
                    raise DeviceError("The power manager did not confirm disabled idle sleep.")
                self.check_identity()
        except (DeviceError, KeyboardInterrupt):
            if not restore:
                for key in reversed(changes):
                    try:
                        if self.read(key) == target[key]:
                            self.write(key, before[key])
                    except DeviceError:
                        continue
            action = "restore-sleep" if desired == SLEEP else "restore"
            raise DeviceError(f"Settings update unverified. Backup retained. Run {action} on the original TV.") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = ("connect", "status", "install", "preview", "enable", "restore", *SLEEP_ACTIONS)
    parser.add_argument("action", choices=actions)
    parser.add_argument("address", type=private_ip)
    parser.add_argument("--adb", type=Path, default=ADB)
    parser.add_argument("--apk", type=Path)
    parser.add_argument("--disable-ambient", action="store_true")
    args = parser.parse_args(argv)
    if args.disable_ambient and args.action != "enable":
        parser.error("--disable-ambient requires enable")
    if args.apk and args.action != "install":
        parser.error("--apk requires install")
    try:
        device = Device(args.adb, args.address)
        device.connect()
        if args.action == "status":
            device.status()
        if args.action in ("install", "enable", "restore", *SLEEP_ACTIONS):
            if not os.environ.get("LOCALAPPDATA"):
                raise DeviceError("LOCALAPPDATA is required.")
            folder = Path(os.environ["LOCALAPPDATA"]) / "Den" / "FireTV"
        if args.action == "install":
            device.install(args.apk or folder / "DenTV.apk")
        if args.action in ("install", "preview"):
            device.preview()
        if args.action in SLEEP_ACTIONS:
            device.configure(folder, sleep_action=args.action)
        if args.action in ("enable", "restore"):
            device.configure(folder, restore=args.action == "restore", ambient=args.disable_ambient)
        return 0
    except DeviceError as error:
        print(error, file=sys.stderr)
    except (OSError, ValueError):
        print("Check local Fire TV files and backup permissions.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
