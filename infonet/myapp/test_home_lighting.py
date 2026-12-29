"""DOC: home_lighting#requests"""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from . import home_colors as colors, home_engine as engine, home_playback, home_worker
from .home_assistant import HomeAssistantError
from .hue_bridge import HueBridge
from .models import HomeEvent, HomeHueLight, HomeLight, HomeListener, HomeRule, HomeScene
from .security import InputError
from .test_comments import identity_map, person_headers


API = '/control/lighting/'
PREVIEW = API + 'preview/'
STATUS = API + 'status/'
SCENES = '/control/admin/scenes/'
RULES = '/control/admin/rules/'
LEFT, RIGHT, EXTRA = (f'12341234-1234-4321-8123-{n:012d}' for n in range(3))
BRIDGE = dict(origin='https://192.168.55.12', key='mock-lighting', fingerprint='b' * 64,
              lights={'left': LEFT, 'right': RIGHT})
ROOM = 'room-' + colors.group_key(['left', 'right'])
EFFECT = dict(action='effect', target=ROOM, kind='flag', level='35', speed='1500',
              color='#ff1729', confirm='play')
MEMBER = dict(secure=True, **person_headers('sam'))
ADMIN = dict(secure=True, **person_headers('alex'))


@override_settings(DEN_ENV='production', DEN_HOME_ADMINS=['alex-node'], DEN_HUE_BRIDGE=BRIDGE,
                   DEN_HOME_ASSISTANT=None, DEN_HOME_BLUETOOTH=None, DEN_DISPLAY_TIME_ZONE='UTC')
class LightingTests(TestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'devices.json'
        path.write_text(json.dumps(identity_map()))
        self.enterContext(override_settings(DEN_DEVICE_MAP_FILE=str(path)))
        HomeLight.objects.create(key='left', name='Desk', room='Office')
        HomeLight.objects.create(key='right', name='Shelf', room='Office')
        self.reads = []
        self.writes = []
        self.elapsed = 0
        self.on_write = None
        self.enterContext(patch.object(HueBridge, '_api', self.bridge_request))
        self.enterContext(patch.object(home_playback, 'monotonic', lambda: self.elapsed))
        self.enterContext(patch.object(home_playback, 'sleep', self.advance))
        self.enterContext(patch.object(home_worker, 'time', SimpleNamespace(sleep=self.advance)))

    def advance(self, seconds):
        self.elapsed += seconds

    def bridge_request(self, kind, identifier=None, body=None):
        self.assertEqual(kind, 'light')
        if body is None:
            self.reads.append(identifier)
            if identifier == LEFT:
                return dict(on={'on': False}, dimming={'brightness': 19}, color={'xy': {'x': 0.3, 'y': 0.2}})
            return dict(on={'on': True}, dimming={'brightness': 86},
                        color_temperature={'mirek': 250, 'mirek_valid': True})
        self.writes.append((identifier, body))
        if self.on_write:
            self.on_write()

    def add_room(self):
        HomeHueLight.objects.create(key='table', identifier=EXTRA, binding=engine.binding())
        HomeLight.objects.create(key='table', room='Kitchen', name='Table')
        return colors.group_key(['table'])

    def queue(self, **fields):
        data = {**EFFECT, **fields} if fields.get('action', 'effect') == 'effect' else {'target': ROOM, **fields}
        reply = self.client.post(API, data, **MEMBER)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()['status'], 'queued')
        return HomeEvent.objects.get(pk=reply.json()['id'])

    def assert_finished(self, item, status):
        item.refresh_from_db()
        self.assertEqual((item.status, item.command), (status, {}))

    def test_verified_csrf_protected_member_access(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(API, EFFECT, **MEMBER).status_code, 403)
        HomeListener.objects.create(node='sam-node', name='Phone', scopes=['presence'])
        token = client.get('/control/listener/', **MEMBER).json()['csrfToken']
        csrf = dict(HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN='https://testserver')
        self.assertEqual(client.post(API, EFFECT, secure=True, **csrf).status_code, 403)
        self.assertEqual(client.post(API, EFFECT, **csrf, **MEMBER).status_code, 200)
        self.assertEqual(HomeEvent.objects.get().actor, 'Sam')
        self.assertEqual(client.post(API, {'action': 'stop'}, **MEMBER).status_code, 403)
        self.assertEqual(HomeEvent.objects.get().status, 'queued')
        self.assertEqual(client.post(API, {'action': 'stop'}, **csrf, **MEMBER).status_code, 200)
        self.assertEqual(HomeEvent.objects.get().status, 'cancelled')
        for url in (PREVIEW, STATUS):
            self.assertEqual(self.client.get(url, EFFECT, secure=True).status_code, 403)
            self.assertEqual(self.client.post(url, EFFECT, **MEMBER).status_code, 405)
        self.assertEqual(self.client.get(API, EFFECT, **MEMBER).status_code, 405)
        for settings in ({'DEN_ENV': 'lan'}, {'DEN_HUE_BRIDGE': None}):
            with self.settings(**settings):
                self.assertEqual(self.client.post(API, EFFECT, **MEMBER).status_code, 403)
                self.assertEqual(self.client.get(PREVIEW, EFFECT, **MEMBER).status_code, 403)
                self.assertEqual(self.client.get(STATUS, **MEMBER).status_code, 403)
        self.assertFalse(self.reads or self.writes)

    def test_preview_and_status_are_read_only(self):
        data = {**EFFECT, 'kind': 'custom', 'sequence': ['#FF1729', '2700', '#2546ff'], 'blend': 'wave'}
        del data['confirm']
        reply = self.client.get(PREVIEW, data, **MEMBER)
        self.assertEqual(reply.json()['target'], 'Office')
        frames = reply.json()['frames']
        self.assertEqual(frames[0][2], [['#ff1729', 35], [2700, 35]])
        self.assertEqual(frames[1][2], [[2700, 35], ['#2546ff', 35]])
        status = self.client.get(STATUS, **MEMBER)
        self.assertEqual(status.json()['active'], '')
        self.assertEqual(status.json()['lights']['left'], {'on': None, 'brightness': None, 'stale': True})
        for response in (reply, status):
            self.assertEqual(response['Cache-Control'], 'no-store')
            for private in (BRIDGE['key'], BRIDGE['origin'], LEFT, RIGHT):
                self.assertNotContains(response, private)
        self.assertFalse(HomeEvent.objects.exists())
        self.assertFalse(self.reads or self.writes)

    def test_invalid_posts_do_not_start_or_cancel_playback(self):
        queued = self.queue()
        for change in (
            dict(action='unknown'), dict(confirm=''), dict(kind='missing'), dict(target='bulb-unknown'),
            dict(speed=999), dict(speed=4001), dict(level=0), dict(level=101), dict(color='#000000'),
            dict(color=1999), dict(color=6501), dict(action='color', color='red'),
            dict(action='level', level='0.9'), dict(kind='custom', sequence=['2000'], blend='fade'),
            dict(kind='custom', sequence=['2700'] * 7, blend='steps'),
            dict(kind='custom', sequence=['2700', '#fffffg'], blend='wave'),
            dict(kind='custom', sequence=['2700', '6500'], blend='invalid'),
        ):
            with self.subTest(change=change):
                reply = self.client.post(API, {**EFFECT, **change}, **MEMBER)
                self.assertEqual(reply.status_code, 400)
        self.assertEqual(self.client.get(STATUS, {'id': -1}, **MEMBER).status_code, 400)
        HomeLight.objects.filter(key='right').update(room='Other')
        self.assertEqual(self.client.post(API, EFFECT, **MEMBER).status_code, 400)
        self.assertEqual(HomeEvent.objects.get().pk, queued.pk)
        self.assertEqual(HomeEvent.objects.get().status, 'queued')

    def test_worker_plays_preview_then_restores_both_lights_once(self):
        preview = self.client.get(PREVIEW, EFFECT, **MEMBER).json()
        event = self.queue()
        self.assertFalse(self.reads or self.writes)
        self.assertEqual(event.command['keys'], ['left', 'right'])
        status = self.client.get(STATUS, {'id': event.pk}, **MEMBER).json()
        self.assertEqual((status['active'], status['status']), (event.detail, 'queued'))
        self.assertEqual(self.client.get(STATUS, {'id': event.pk}, **ADMIN).json()['status'], 'unknown')
        home_worker.dispatch(None)
        self.assert_finished(event, 'sent')
        home_worker.dispatch(None)
        self.assertEqual(self.reads, [LEFT, RIGHT])
        self.assertEqual(len(self.writes), 2 * len(preview['frames']) + 2)
        self.assertIn('color', self.writes[0][1])
        self.assertEqual(self.writes[2][1]['color_temperature'], {'mirek': 200})
        self.assertNotEqual(self.writes[0][1]['color'], self.writes[4][1]['color'])
        self.assertEqual(self.writes[-2:], [
            (LEFT, dict(on={'on': False}, dimming={'brightness': 19}, dynamics={'duration': 0},
                        color={'xy': {'x': 0.3, 'y': 0.2}})),
            (RIGHT, dict(on={'on': True}, dimming={'brightness': 86}, dynamics={'duration': 0},
                         color_temperature={'mirek': 250})),
        ])
        status = self.client.get(STATUS, {'id': event.pk}, **MEMBER).json()
        self.assertEqual((status['active'], status['status']), ('', 'sent'))

    def test_stop_during_first_write_restores_only_touched_lamp(self):
        event = self.queue()
        responses = []

        def stop():
            self.on_write = None
            responses.append(self.client.post(API, {'action': 'stop'}, **ADMIN).json()['status'])
            responses.append(self.client.get(STATUS, **MEMBER).json()['stopping'])

        self.on_write = stop
        home_worker.dispatch(None)
        self.assert_finished(event, 'cancelled')
        self.assertEqual(responses, ['stopping', True])
        self.assertEqual([key for key, _ in self.writes], [LEFT, LEFT])
        self.assertEqual(self.writes[-1][1]['on'], {'on': False})

    def test_shutdown_stops_active_pattern_and_restores_lamps(self):
        stop = Event()
        event = self.queue()

        def shutdown():
            if len(self.writes) == 2:
                stop.set()

        self.on_write = shutdown
        home_worker.dispatch(None, stop)
        self.assert_finished(event, 'cancelled')
        self.assertEqual([key for key, _ in self.writes], [LEFT, RIGHT, LEFT, RIGHT])
        self.assertEqual([body['dimming']['brightness'] for _, body in self.writes[-2:]], [19, 86])

    def test_new_manual_setting_interrupts_active_effect_and_survives_restore(self):
        event = self.queue()

        def replace():
            self.on_write = None
            self.queue(action='color', color='2700', level=78, target='bulb-left')

        self.on_write = replace
        home_worker.dispatch(None)
        self.assert_finished(event, 'cancelled')
        self.assertEqual(self.writes[-1][1]['on'], {'on': False})
        home_worker.dispatch(None)
        self.assertEqual(len(self.writes), 3)
        self.assertEqual(self.writes[-1], (LEFT, dict(on={'on': True}, dimming={'brightness': 78},
                         dynamics={'duration': 400}, color_temperature={'mirek': 370})))

    def test_lost_response_clears_payload_after_best_effort_restore(self):
        event = self.queue()

        def fail():
            self.on_write = None
            raise HomeAssistantError('private device details')

        self.on_write = fail
        home_worker.dispatch(None)
        self.assert_finished(event, 'partial')
        self.assertNotIn('private', event.detail)
        self.assertEqual(len(self.writes), 2)
        self.assertEqual(self.writes[-1][1]['on'], {'on': False})

    def test_expired_and_replaced_patterns_never_start(self):
        first = self.queue()
        latest = self.queue(kind='flash')
        self.assert_finished(first, 'cancelled')
        HomeEvent.objects.filter(pk=latest.pk).update(at=timezone.now() - timedelta(seconds=6))
        home_worker.dispatch(None)
        self.assert_finished(latest, 'expired')
        self.assertFalse(self.reads or self.writes)

    def test_room_off_attempts_each_light_even_when_first_is_offline(self):
        event = self.queue(action='off')
        def lose_connection():
            self.on_write = None
            raise HomeAssistantError()
        self.on_write = lose_connection
        home_worker.dispatch(None)
        self.assert_finished(event, 'partial')
        self.assertEqual([key for key, _ in self.writes], [LEFT, RIGHT])

    def test_room_levels_and_all_room_power(self):
        self.add_room()
        room = self.queue(action='level', level=12)
        self.assertEqual(room.command['levels'], {'left': 12, 'right': 12})
        all_lamps = self.queue(action='off', target='all-' + colors.group_key(engine.light_keys()))
        home_worker.dispatch(None)
        home_worker.dispatch(None)
        self.assert_finished(room, 'sent')
        self.assert_finished(all_lamps, 'sent')
        self.assertEqual(self.writes[-3:], [(key, {'on': {'on': False}}) for key in (LEFT, RIGHT, EXTRA)])

    def test_scene_prefill_round_trip_and_member_recall(self):
        self.add_room()
        initial = dict(target=ROOM, color='#FFA123', level=62)
        reply = self.client.get(SCENES + 'new/', initial, **ADMIN)
        self.assertContains(reply, 'value="#ffa123" selected', count=2)
        self.assertFalse(HomeScene.objects.exists())
        data = dict(name='Reading', level_left=62, color_left='#FFA123', level_right=28, color_right='2700',
                    level_table=0, color_table='#ff1729')
        self.assertEqual(self.client.post(SCENES + 'new/', data, **MEMBER).status_code, 403)
        self.assertEqual(self.client.post(SCENES + 'new/', data, **ADMIN).status_code, 302)
        scene = HomeScene.objects.get()
        self.assertEqual(scene.levels, {'left': {'level': 62, 'color': '#ffa123'},
                                        'right': {'level': 28, 'color': '2700'}, 'table': 0})
        edit = self.client.get(f'{SCENES}{scene.pk}/', **ADMIN)
        self.assertContains(edit, 'value="#ffa123" selected')
        self.assertContains(edit, 'value="2700" selected')
        self.assertFalse(HomeEvent.objects.filter(status='queued').exists())
        self.client.post('/control/action/', dict(action='scene', key=f'custom:{scene.pk}'), **MEMBER)
        home_worker.dispatch(None)
        self.assertEqual([key for key, _ in self.writes], [LEFT, RIGHT, EXTRA])
        self.assertIn('color', self.writes[0][1])
        self.assertEqual(self.writes[1][1]['color_temperature'], {'mirek': 370})
        self.assertEqual(self.writes[2][1], {'on': {'on': False}})

    def test_paired_colors_use_same_order_for_saving_and_sending(self):
        selection = dict(target=ROOM, color='#FF1729', second='3200', level=45)
        prefill = self.client.get(SCENES + 'new/', selection, **ADMIN)
        self.assertEqual([(b.key, b.color) for b in prefill.context['lights']],
                         [('left', '#ff1729'), ('right', '3200')])
        command = self.queue(action='color', **selection)
        self.assertEqual(command.command['colors'], {'left': '#ff1729', 'right': '3200'})
        self.assertEqual(self.client.post(API, {**selection, 'action': 'color', 'second': '0'},
                                          **MEMBER).status_code, 400)

    def test_invalid_color_cannot_create_scene_or_enqueue(self):
        for color in ('#000000', '#f', '6501', '2000.0', 'invalid'):
            data = dict(name='Desk scene', level_left=10, color_left=color)
            self.assertEqual(self.client.post(SCENES + 'new/', data, **ADMIN).status_code, 400)
        for levels, tones in [({'left': 0}, {'left': '2700'}), ({'left': 2}, {'right': '3000'})]:
            with self.assertRaises(InputError):
                engine.issue('Sam', 'Invalid', dict(levels=levels, colors=tones), timezone.now())
        self.assertFalse(HomeScene.objects.exists() or HomeEvent.objects.exists())

    def test_routine_rooms_are_explicit_and_old_presets_do_not_expand(self):
        slug = f'room:{self.add_room()}:welcome'
        self.assertEqual(set(engine.scenes()['on'][1]['levels']), {'left', 'right', 'table'})
        self.assertEqual(engine.scenes(routines=True)['on'][1]['levels'], {'left': 100, 'right': 100})
        self.assertEqual(engine.scenes(routines=True)['welcome'][1]['levels'], {'left': 60, 'right': 60})
        self.assertContains(self.client.get(RULES + 'new/', **ADMIN), f'value="{slug}"')
        now = timezone.now()
        data = dict(name='Kitchen', trigger='clock', start=now.strftime('%H:%M'),
                    days=[str(now.weekday())], mode='run', scene=slug)
        self.assertEqual(self.client.post(RULES + 'new/', data, **ADMIN).status_code, 302)
        engine.ingest({}, now, clock=True)
        item = HomeEvent.objects.get(status='queued')
        self.assertEqual(item.command, {'rule': HomeRule.objects.get().pk, 'levels': {'table': 60}})
        home_worker.dispatch(None)
        self.assert_finished(item, 'sent')
        self.assertEqual(self.writes, [(EXTRA, {'on': {'on': True}, 'dimming': {'brightness': 60}})])
        HomeLight.objects.filter(key='left').update(room='Kitchen')
        self.assertNotIn(slug, engine.scenes(routines=True))
        engine.ingest({}, now + timedelta(days=7), clock=True)
        self.assertEqual(HomeEvent.objects.latest('pk').detail, 'Scene unavailable')
        self.assertFalse(HomeEvent.objects.filter(status='queued').exists())


@override_settings(DEN_ENV='development', DEN_DEVICE_MAP_FILE='', DEN_HUE_BRIDGE=None)
class LightingPracticeTests(TestCase):
    def test_demo_changes_only_virtual_levels_and_leaves_no_pending_playback(self):
        data = {**EFFECT, 'target': 'bulb-a1'}
        preview = self.client.get(PREVIEW, data)
        self.assertEqual(preview.json()['target'], 'A19 1')
        self.assertEqual(self.client.post(API, data).json()['status'], 'simulated')
        self.assertFalse(HomeLight.objects.exists())
        tone = dict(action='color', target='bulb-a1', level=35, color='#ff1729')
        self.assertEqual(self.client.post(API, tone).json()['status'], 'simulated')
        state = self.client.get(STATUS).json()
        self.assertEqual(state['lights']['a1'], {'on': True, 'brightness': 35, 'stale': False})
        self.assertEqual(state['lights']['a2']['brightness'], 60)
        self.assertEqual(state['active'], '')
        self.assertFalse(HomeEvent.objects.exclude(command={}).exists())

    def test_every_effect_and_speed_fit_the_playback_limits(self):
        for count in range(1, 9):
            for kind in colors.EFFECTS:
                for speed in (1500, 2500, 4000):
                    spec = dict(kind=kind, speed=speed, level=100, color='#ff1729',
                                sequence=['#ff1729', '2000', '6500', '#ff1729', '#00c7bc', '#00ff11'], blend='wave')
                    frames = colors.pattern(spec, count)
                    self.assertLessEqual(sum(frame[0] for frame in frames), 36000)
                    self.assertTrue(1 <= len(frames) <= 24)
                    for hold, fade, looks in frames:
                        self.assertGreaterEqual(hold, 1000)
                        self.assertTrue(0 <= fade <= hold)
                        self.assertEqual(len(looks), count)
                        self.assertTrue(all(1 <= level <= (65 if kind == 'flash' else 100) for _, level in looks))
        with self.assertRaises(InputError):
            colors.pattern(dict(kind='flag', speed=1500, level=100, color='#ff1729'), 9)
