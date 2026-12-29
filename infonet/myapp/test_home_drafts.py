"""DOC: home_drafts#verification"""
from unittest import TestCase

from .home_drafts import parse_draft


TRIGGERS = {
    'clock': 'At a set time',
    'phone:mobile@3': 'iPhone arrives home',
    'arrival:mobile@3': 'iPhone arrives + door opens',
    'sensor:dusk': 'Sunset',
    'sensor:door': 'Door turns on or opens',
}
SCENES = {'evening': 'Evening', 'welcome': 'Welcome home', 'custom:8': 'Movie night'}


class DraftTests(TestCase):
    def test_weekday_clock(self):
        self.assertEqual(parse_draft('Weekdays at 5 pm, run Evening', TRIGGERS, SCENES), {
            'name': 'Evening', 'trigger': 'clock', 'days': list('01234'), 'start': '17:00',
            'end': '', 'scene': 'evening', 'mode': 'observe', 'door': '',
        })
        self.assertEqual(parse_draft('  At  12:05Am,  run   MOVIE NIGHT ', TRIGGERS, SCENES), {
            'name': 'Movie night', 'trigger': 'clock', 'days': list('0123456'), 'start': '00:05',
            'end': '', 'scene': 'custom:8', 'mode': 'observe', 'door': '',
        })
        for literal, result in (('12 pm', '12:00'), ('18:30', '18:30'), ('7:09 pm', '19:09')):
            draft = parse_draft(f'Weekends at {literal}, run Evening', TRIGGERS, SCENES)
            self.assertEqual(draft['start'], result)
            self.assertEqual(draft['days'], ['5', '6'])

    def test_phone_arrival_uses_named_device_only(self):
        draft = parse_draft('When iPhone arrives on weekdays between 4 pm and 8 pm, run Welcome home',
                            TRIGGERS, SCENES)
        self.assertEqual(draft, {
            'name': 'Welcome home', 'trigger': 'phone:mobile@3', 'days': list('01234'), 'start': '16:00',
            'end': '20:00', 'scene': 'welcome', 'mode': 'observe', 'door': '',
        })
        draft = parse_draft('When Blue phone arrives home between 15:30 and 21:00, run Evening',
                            {'phone:blue_phone': 'Blue Phone arrives home'}, SCENES)
        self.assertEqual(draft['trigger'], 'phone:blue_phone')
        self.assertEqual(draft['days'], list('0123456'))

    def test_sunset_requires_named_sensor(self):
        draft = parse_draft('At sunset, run Evening', TRIGGERS, SCENES)
        self.assertEqual(draft['trigger'], 'sensor:dusk')
        self.assertEqual((draft['start'], draft['end'], draft['mode']), ('00:00', '23:59', 'observe'))
        for choices in ({'clock': 'Sunset'}, {}, {**TRIGGERS, 'sensor:sun': 'Sunset'}):
            with self.assertRaises(ValueError):
                parse_draft('At sunset, run Evening', choices, SCENES)

    def test_ambiguous_or_missing_choices(self):
        arrival = 'When iPhone arrives between 15:00 and 21:00, run Evening'
        for choices in ({'arrival:1': 'iPhone arrives home'}, {**TRIGGERS, 'phone:second': 'IPHONE arrives home'}):
            with self.assertRaises(ValueError):
                parse_draft(arrival, choices, SCENES)
        for choices in ({}, {**SCENES, 'custom:4': 'EVENING'}):
            with self.assertRaises(ValueError):
                parse_draft('At 5pm, run Evening', TRIGGERS, choices)
        with self.assertRaises(ValueError):
            parse_draft('At 5pm, run Evening', {}, SCENES)

    def test_reject_unknown_modifiers_and_invalid_times(self):
        errors = set()
        for text in (
            None, '', ' ' * 201 + 'At 8 am, run Evening', 'At 8 am,\nrun Evening',
            'At 8 am run Evening', 'Weekdays at 8, run Evening', 'Tomorrow at 8am, run Evening',
            'At 24:00, run Evening', 'At 5:60pm, run Evening', 'At 13 pm, run Evening',
            'At 0 am, run Evening', 'At 17:00, run custom:8', 'At 20:30, run Movie',
            'At 8 am, run Evening, run Movie night', 'At sunset, run Evening unless away',
            'When iPhone arrives between 9 pm and 2 am, run Evening',
            'When iPhone arrives between 8 pm and 20:00, run Evening',
            'When iPhone arrives with the door open between 1 pm and 3 pm, run Evening',
            'When iPhone arrives on vacation between 1 pm and 3 pm, run Evening',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError) as error:
                parse_draft(text, TRIGGERS, SCENES)
            errors.add(str(error.exception))
        self.assertEqual(len(errors), 1)
