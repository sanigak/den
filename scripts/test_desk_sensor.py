"""DOC: desk_sensor#verification"""
import json
import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('Install NumPy to check the optional desk sensor.')

if __package__:
    from .desk_sensor import Sensor
else:
    from desk_sensor import Sensor


WALL = (.04, .06, .43, .31)
DESK = (.21, .37, .85, .96)


def scene(occupied=False, light=140):
    """Synthetic wall, chair and tabletop. No household images."""
    view = np.full((270, 480), 140., dtype=np.float32)
    view[108:178, 110:390] = 124
    view[170:198, 102:406] = 184
    view[198:260, 102:406] = 74
    view[116:166, 130:202] = 185
    view[121:160, 136:196] = 157
    view[192:256, 185:328] = 96
    if occupied:
        view[116:250, 192:317] = 46
        view[108:146, 233:275] = 78
    return np.clip(view * (light / 140), 0, 255).astype(np.uint8)


def batch(*args, **kwargs):
    return [scene(*args, **kwargs) for _ in range(6)]


def settle(sensor, frame):
    for _ in range(6):
        result = sensor.update(frame, WALL, DESK)
    return result


def calibrated():
    sensor = Sensor()
    sensor.learn('clear', batch(), WALL, DESK)
    sensor.learn('occupied', batch(True), WALL, DESK)
    return sensor


class SensorTests(unittest.TestCase):
    def test_default_brightness_and_explicit_calibration(self):
        sensor = Sensor()
        for light, status in [(38, 'dark'), (102, 'dim'), (204, 'bright')]:
            result = settle(sensor, scene(light=light))
            self.assertEqual(result, dict(ambient_light=status, desk_occupancy='calibrate',
                                          level=round(100 * light / 255)))
        for kind, light in [('bright', 205), ('dark', 38)]:
            self.assertIsNone(sensor.learn(kind, batch(light=light), WALL, DESK))
        self.assertEqual(settle(sensor, scene(light=31))['level'], 0)
        self.assertEqual(settle(sensor, scene(light=122))['level'], 50)
        self.assertEqual(settle(sensor, scene(light=220))['level'], 100)

    def test_desk_in_either_order_and_small_noise(self):
        rng = np.random.default_rng(2)
        for order in [('occupied', 'clear'), ('clear', 'occupied')]:
            sensor = Sensor()
            for kind in order:
                self.assertEqual(settle(sensor, scene())['desk_occupancy'], 'calibrate')
                sensor.learn(kind, batch(kind == 'occupied'), WALL, DESK)
            for kind in order:
                frame = scene(kind == 'occupied', light=149)
                frame = np.clip(frame + rng.normal(0, 3, frame.shape), 0, 255).astype(np.uint8)
                self.assertEqual(settle(sensor, frame)['desk_occupancy'], kind)

    def test_no_auto_learning_or_guessing_on_unfamiliar_frames(self):
        sensor = calibrated()
        before = sensor.export()
        for occupied in (False, True):
            self.assertEqual(settle(sensor, scene(occupied))['desk_occupancy'],
                             'occupied' if occupied else 'clear')
        box = scene()
        box[135:247, 117:240] = 219
        midway = ((scene().astype(float) + scene(True)) / 2).astype(np.uint8)
        for frame in [box, midway, scene(True, 21), scene(light=209), np.roll(scene(True), 92, axis=1),
                      np.roll(scene(), 90, axis=1), np.roll(scene(True), 64, axis=0)]:
            for _ in range(24):
                self.assertEqual(sensor.update(frame, WALL, DESK)['desk_occupancy'], 'unclear')
        self.assertEqual(before, sensor.export())

    def test_transition_and_loss_of_view(self):
        sensor = calibrated()
        self.assertEqual(settle(sensor, scene())['desk_occupancy'], 'clear')
        for _ in range(2):
            self.assertEqual(sensor.update(scene(True), WALL, DESK)['desk_occupancy'], 'unclear')
        self.assertEqual(sensor.update(scene(True), WALL, DESK)['desk_occupancy'], 'occupied')
        for light in [0, 5, 119, 255]:
            result = sensor.update(np.full((270, 480), light, dtype=np.uint8), WALL, DESK)
            self.assertEqual(result['ambient_light'], 'unclear')
            self.assertEqual(result['desk_occupancy'], 'unclear')
        self.assertEqual(sensor.update(scene(True), WALL, DESK)['desk_occupancy'], 'unclear')

    def test_only_optional_light_pair_changes_scale_and_rejects_dim_desk(self):
        sensor = Sensor()
        sensor.learn('dark', batch(light=62), WALL, DESK)
        self.assertEqual(settle(sensor, scene(light=122))['level'], round(100 * 122 / 255))
        sensor.learn('bright', batch(light=200), WALL, DESK)
        self.assertEqual(settle(sensor, scene(light=131))['level'], 50)
        self.assertEqual(sensor.update(scene(light=202), WALL, DESK)['ambient_light'], 'dim')
        with self.assertRaises(ValueError):
            sensor.learn('clear', batch(light=80), WALL, DESK)
        sensor.learn('clear', batch(light=140), WALL, DESK)
        sensor.reset('desk')
        self.assertEqual(sensor.learned(), {'dark', 'bright'})

    def test_invalid_regions_and_frames(self):
        sensor = calibrated()
        for frame in (None, np.zeros((80, 160)), np.zeros((120, 80, 3), np.uint8),
                      np.zeros((0, 0), np.uint8), np.arange(250, dtype=np.uint8)):
            with self.assertRaises(ValueError):
                sensor.update(frame, WALL, DESK)
        for roi in [[1, 0, 0, 1], (.4, .4, .9, .3), (0, .01, .01, .1), (0, 1),
                    (0, np.nan, 1, 1), (True, 0, .5, 1), (0, 0, 1, 1.01), None, '1234']:
            with self.assertRaises(ValueError):
                sensor.update(scene(), roi, DESK)
            with self.assertRaises(ValueError):
                sensor.learn('occupied', batch(True), WALL, roi)
        with self.assertRaises(ValueError):
            sensor.learn('dark', batch() + [scene()[::2, ::2]], WALL, DESK)
        with self.assertRaises(ValueError):
            sensor.learn('occupied', batch(True) + [np.roll(scene(True), 15, axis=1)], WALL, DESK)

    def test_profile_requires_bounded_finite_values_with_exact_keys(self):
        sensor = calibrated()
        data = sensor.export()
        for invalid in [[], {}, {'version': True}, {'version': 1, 'frame': [0]},
                        dict(data, dark=-1), dict(data, bright=300), dict(data, clear=data['occupied']),
                        dict(data, clear=[]), dict(data, clear={}), dict(data, dark=64, bright=72)]:
            with self.assertRaises(ValueError):
                Sensor(invalid)
        for bad in ['nan', float('nan'), float('inf'), False, -555, [0], {'s': 1}]:
            with self.assertRaises(ValueError):
                Sensor(dict(data, clear=dict(data['clear'], tone=bad)))
        restored = Sensor(data)
        data['clear']['tone'] = 0
        self.assertEqual(sensor.export(), restored.export())

    def test_no_frame_or_pixel_array_retained(self):
        import weakref
        sensor = Sensor()
        samples = batch()
        latest = weakref.ref(samples[-1])
        sensor.learn('clear', samples, WALL, DESK)
        sensor.update(samples[-1], WALL, DESK)
        del samples
        self.assertIsNone(latest())
        profile = sensor.export()
        self.assertTrue(all(type(value) in (int, float) for value in profile['clear'].values()))

    def test_calibration_errors_leave_valid_references_alone(self):
        sensor = calibrated()
        sensor.learn('bright', batch(light=180), WALL, DESK)
        before = sensor.export()
        for kind, frames in [('clear', batch(True)), ('occupied', batch()), ('clear', batch(light=203)),
                             ('clear', batch()[:5]), ('clear', batch(light=8)),
                             ('occupied', batch(True) + [scene()]), ('unknown', batch()),
                             ('dark', batch(light=172)), ('dark', batch(light=200)),
                             ('bright', batch(light=175) + [scene(light=137)])]:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                sensor.learn(kind, frames, WALL, DESK)
            self.assertEqual(sensor.export(), before)

    def test_history_does_not_retain_images(self):
        sensor = calibrated()
        sensor.learn('bright', batch(light=201), WALL, DESK)
        sensor.learn('dark', batch(light=44), WALL, DESK)
        profile = json.dumps(sensor.export(), allow_nan=False)
        self.assertLess(len(profile), 1024)
        restored = Sensor(json.loads(profile))
        self.assertEqual(settle(sensor, scene(True)), settle(restored, scene(True)))
        restored.reset('history')
        self.assertEqual(restored.export(), sensor.export())
        self.assertEqual(restored.update(scene(True), WALL, DESK)['desk_occupancy'], 'unclear')
        restored.reset('light')
        self.assertEqual(restored.learned(), {'clear', 'occupied'})
        restored.reset('desk')
        self.assertEqual(restored.learned(), set())
        self.assertEqual(settle(restored, scene(True))['desk_occupancy'], 'calibrate')
        with self.assertRaises(ValueError):
            restored.reset('all')


if __name__ == '__main__':
    unittest.main()
