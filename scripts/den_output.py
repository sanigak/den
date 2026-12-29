"""DOC: den_output#running"""
from contextlib import closing
import argparse
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import io
import math
import os
from pathlib import Path
import re
import secrets
import struct
import subprocess
import sys
import time
from urllib.parse import urlencode
import wave

if __package__:
    from . import den_agent
else:
    import den_agent


ROUTE = '/control/output/'
PLAYER = 'http://127.0.0.1:8765/'
CHIMES = {
    'welcome': ((0, 392), (.17, 494), (.34, 587)),
    'soft': ((0, 330), (.24, 440)),
    'bell': ((0, 659), (.02, 988)),
}
OUTPUTS = {'speaker': tuple(CHIMES), 'tv_output': ('resume',)}
CHANNELS = ('left', 'right')
LOG = den_agent.LOG


# DOC: den_output#chimes
def chime(cue, channel=None):
    if channel is not None and channel not in CHANNELS:
        raise ValueError
    # Two zero bytes silence the unused side of each stereo frame.
    frame = struct.Struct({None: '<h', 'left': '<h2x', 'right': '<2xh'}[channel])
    notes = CHIMES[cue]
    pcm, rate = bytearray(), 22050
    for sample in range(int((notes[-1][0] + .8) * rate)):
        total = 0.
        for start, frequency in notes:
            age = sample / rate - start
            if 0 <= age < .8:
                envelope = min(age * 45, 1., (.8 - age) * 15) * math.exp(-5.5 * age)
                total += envelope * math.sin(math.tau * frequency * age)
        pcm.extend(frame.pack(round(total * 1800)))
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setparams((1 if channel is None else 2, 2, rate, 0, 'NONE', ''))
        wav.writeframes(pcm)
    return buffer.getvalue()


def _play(cue, channel):
    import winsound
    winsound.PlaySound(chime(cue, channel), winsound.SND_MEMORY | winsound.SND_NODEFAULT | winsound.SND_SYNC)


def _check_stereo():
    print('  Check the default Windows output and volume first.')
    print('  This plays a soft chime on the left, then on the right. No connection to Den.')
    if input('  Type YES to play both chimes now > ').strip().lower() != 'yes':
        return 0
    try:
        print('  Left')
        _play('soft', 'left')
        time.sleep(.6)
        print('  Right')
        _play('soft', 'right')
    except (OSError, RuntimeError, ImportError):
        print('  Check the default Windows output. Could not complete the stereo check.')
        return 1
    return 0


# DOC: den_output#tv
def _status():
    with closing(HTTPConnection('127.0.0.1', 8765, timeout=2.5)) as client:
        client.request('GET', '/api/player', headers={'X-Den-Player': 'status'})
        with client.getresponse() as response:
            data = den_agent.read_json(response, 256)
    if (set(data) != {'player', 'active', 'receipt'} or data['player'] != 'den-tv-v1'
            or type(data['active']) is not bool or type(data['receipt']) is not str
            or not re.fullmatch(r'(?:[0-9a-f]{32})?', data['receipt'])):
        raise ValueError
    return data


def _signal_file():
    home = os.environ.get('LOCALAPPDATA', '')
    if not Path(home).is_absolute() or home.startswith(('\\\\', '//')):
        raise ValueError
    folder = Path(home) / 'Den' / 'TV'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'resume.txt'
    if path.exists():
        with path.open('rb') as existing:
            if (time.time() - os.fstat(existing.fileno()).st_mtime < 5
                    or not re.fullmatch(b'[a-f0-9]{32}', existing.read(33))):
                raise ValueError
        path.unlink()
    return path


class LocalTV:
    process = None

    def _ready(self):
        try:
            return _status()
        except ConnectionRefusedError:
            pass
        script = Path(__file__).resolve().parents[2] / 'den-tv' / 'station.py'
        if not script.is_file() or (self.process and self.process.poll() is None):
            raise ValueError
        LOG.debug('tv starting local station')
        self.process = subprocess.Popen(
            [sys.executable, '-B', str(script)], cwd=script.parent, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and self.process.poll() is None:
            time.sleep(.25)
            try:
                return _status()
            except ConnectionRefusedError:
                pass
        raise TimeoutError

    def resume(self):
        status = self._ready()
        path, token = _signal_file(), secrets.token_hex(16)
        with path.open('xb') as request:
            request.write(token.encode('ascii'))
        deadline = time.monotonic() + 5
        try:
            if not status['active']:
                LOG.debug('tv opening local player')
                os.startfile(PLAYER)
            while time.monotonic() < deadline:
                time.sleep(.25)
                if _status()['receipt'] == token and time.monotonic() < deadline:
                    return
            raise TimeoutError
        finally:
            with path.open('rb') as request:
                own = request.read(33) == token.encode('ascii')
            if own:
                path.unlink()

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)


# DOC: den_output#delivery
def _request(origin, enabled, form):
    def validate(reply):
        scopes = reply.get('scopes')
        if (set(reply) != {'scopes', 'csrfToken'} or type(scopes) is not list
                or any(type(key) is not str or key not in OUTPUTS for key in scopes)
                or len(scopes) != len(set(scopes)) or not enabled.issubset(scopes)):
            raise ValueError

    if not den_agent.origin_value(origin).startswith('https://') or not enabled or not enabled <= OUTPUTS.keys():
        raise ValueError
    with closing(HTTPSConnection(origin[8:], timeout=4)) as client:
        started = time.monotonic()
        LOG.debug('csrf GET start')
        headers = den_agent.csrf_headers(client, origin, ROUTE, validate=validate)
        LOG.debug('csrf GET http=200 elapsed_ms=%.1f', (time.monotonic() - started) * 1000)
        LOG.debug('%s POST start', form['action'])
        client.request('POST', ROUTE, body=urlencode(form).encode('ascii'), headers=headers)
        with client.getresponse() as response:
            LOG.debug('%s POST response http=%d%s', form['action'], response.status, den_agent._trace(response))
            data = den_agent.read_json(response)
        LOG.debug('%s POST http=200 elapsed_ms=%.1f', form['action'], (time.monotonic() - started) * 1000)
    if data.get('ok') is not True:
        raise ValueError
    return data


def _command(data, enabled, stereo):
    if set(data) != {'ok', 'command'}:
        raise ValueError
    job = data['command']
    if job is None:
        return None
    if type(job) is not dict or set(job) - {'channel'} != {'event', 'output', 'cue'}:
        raise ValueError
    event, output, cue = job['event'], job['output'], job['cue']
    if (type(event) is not int or not 1 <= event < 2**63 or type(output) is not str
            or output not in enabled or output not in OUTPUTS or type(cue) is not str or cue not in OUTPUTS[output]):
        raise ValueError
    if 'channel' in job and (not stereo or output != 'speaker' or job['channel'] not in CHANNELS):
        raise ValueError
    return event, output, cue, job.get('channel')


class Receiver:
    def __init__(self, origin, enabled, *, stereo=False):
        self.origin = origin
        self.enabled = frozenset(enabled)
        if type(stereo) is not bool or (stereo and 'speaker' not in self.enabled):
            raise ValueError
        self.stereo = stereo
        self.tv = LocalTV()
        self.last = 0

    def once(self):
        start = time.monotonic()
        poll = {'action': 'poll', **{key: 1 for key in sorted(self.enabled)}}
        if self.stereo:
            poll['stereo'] = 1
        data = _request(self.origin, self.enabled, poll)
        command = _command(data, self.enabled, self.stereo)
        if command is None:
            return
        event, output, cue, channel = command
        if event <= self.last:
            LOG.debug('command discarded duplicate')
            return
        self.last = event
        if time.monotonic() - start > 10:
            LOG.debug('command discarded late')
            return
        started = time.monotonic()
        try:
            if output == 'speaker':
                _play(cue, channel)
                result = 'played'
            else:
                self.tv.resume()
                result = 'resumed'
        except (OSError, RuntimeError, HTTPException, den_agent.Rejected, ValueError, ImportError) as error:
            LOG.debug('local action failed error=%s', type(error).__name__)
            result = 'failed'
        LOG.debug('output=%s result=%s elapsed_ms=%.1f', output, result, (time.monotonic() - started) * 1000)
        print({'played': 'Chime played.', 'resumed': 'Den TV resumed.',
               'failed': 'Could not confirm playback. Check the local output.'}[result])
        reply = _request(self.origin, self.enabled, {'action': 'ack', 'event': event, 'result': result})
        if reply != {'ok': True}:
            raise ValueError

    def watch(self):
        try:
            while True:
                start = time.monotonic()
                try:
                    self.once()
                except den_agent.Rejected as error:
                    status = error.args[0]
                    LOG.debug('request rejected http=%d', status)
                    if status != 429 and status < 500:
                        print('Den declined the request. Check output permissions in Den Admin.')
                        return 1
                    print('Den is busy. Waiting for the next check.')
                except (HTTPException, OSError) as error:
                    LOG.debug('connection failed error=%s', type(error).__name__)
                    print('Connection interrupted. Checking again shortly.')
                except (ValueError, argparse.ArgumentTypeError) as error:
                    LOG.debug('invalid response error=%s', type(error).__name__)
                    print('Unexpected response or permissions. Check Den Admin before restarting.')
                    return 1
                time.sleep(max(1, 8 - (time.monotonic() - start)))
        finally:
            self.tv.close()


def main():
    if sys.platform != 'win32':
        print('Den Output requires Windows.')
        return 1
    print('\n  DEN  /  Outputs on this PC\n')
    print('  1  Play gentle chimes through the default Windows output')
    print('  2  Resume Den TV or open the shared player on this PC')
    print('  3  Allow both')
    print('  4  Allow chimes including left or right channel playback')
    print('  5  Allow chimes including left or right playback and Den TV')
    print('  T  Test left then right locally and exit')
    print('  Q  Quit\n')
    print('  Leave this window open to allow the selected actions.')
    print('  Ctrl+C stops requests and any station this helper started.')
    try:
        choice = input('\n  Choose an option > ').strip().upper()
        if choice == 'T':
            return _check_stereo()
        enabled = {'1': ['speaker'], '2': ['tv_output'], '3': list(OUTPUTS),
                   '4': ['speaker'], '5': list(OUTPUTS)}.get(choice)
        if not enabled:
            return 0
        try:
            origin = den_agent.private_origin()
        except ValueError:
            print('Check the private Den address in deploy/live-url.txt.')
            return 1
        print(f'\n  Requests will come from {origin}.')
        if 'speaker' in enabled:
            print('  Check your default Windows output and volume before allowing chimes.')
        if input('  Type YES to allow these actions until stopped > ').strip().lower() != 'yes':
            return 0
        with den_agent._diagnostics(False, output=True):
            LOG.debug('manual output session enabled=%d', len(enabled))
            print('  Checking Den every eight seconds. Press Ctrl+C to stop.')
            return Receiver(origin, enabled, stereo=choice in ('4', '5')).watch()
    except (KeyboardInterrupt, EOFError):
        print('  Den Output stopped.')
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
