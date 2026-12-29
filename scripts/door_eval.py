"""DOC: door_eval#replay"""
import argparse
from array import array
import json
import math

if __package__:
    from .door_stream import RATE, _Detector
else:
    from door_stream import RATE, _Detector


def evaluate(door, other, blocks, openings, *, margin=0.2):
    if not isinstance(openings, (list, tuple)):
        raise ValueError('Use a list or tuple of opening frame numbers.')
    previous = -1
    for frame in openings:
        if type(frame) is not int or frame <= previous:
            raise ValueError('Opening frames must be strictly increasing nonnegative integers.')
        previous = frame

    detector = _Detector(door, other, margin=margin)
    captured = index = hits = false_alerts = total_delay = worst_delay = 0
    for block in blocks:
        frames, ready = detector.append(block)
        captured += frames
        if ready is None:
            continue
        excess, window = ready
        end = captured - excess
        if not detector.edge(detector.matches(window), end / RATE):
            continue

        # Only match an opening that contributed samples to this exact window.
        while index < len(openings) and openings[index] < end - RATE:
            index += 1
        if index == len(openings) or openings[index] >= end:
            false_alerts += 1
            continue
        delay = captured - openings[index]
        hits += 1
        total_delay += delay
        worst_delay = max(worst_delay, delay)
        index += 1

    if captured < RATE or (openings and openings[-1] + RATE > captured):
        raise ValueError('Replay at least one second and include a full second after each opening.')
    return {
        'offline': True, 'margin': margin, 'duration_seconds': captured / RATE,
        'openings': len(openings), 'hits': hits, 'misses': len(openings) - hits,
        'false_alerts': false_alerts, 'false_alerts_per_hour': false_alerts * 3600 * RATE / captured,
        'mean_latency_ms': 1000 * total_delay / (hits * RATE) if hits else None,
        'max_latency_ms': 1000 * worst_delay / RATE if hits else None,
    }


# DOC: door_eval#example
def _tone(frequency, impact=False):
    samples = array('h', [0]) * RATE
    for i in range(RATE // 4 if impact else 0, RATE):
        t = i / RATE
        level = math.exp(-25 * (t - .25)) if impact else 1
        samples[i] = int(12000 * level * math.sin(2 * math.pi * frequency * t))
    return samples


def example(margin=0.2):
    sequence = array('h', [0]) * (18 * RATE)
    openings = []
    for second, hz, label in [(1, 185, 'door'), (3, 180, 'door'), (5, 680, 'tone'),
                              (8, 170, 'door'), (15, 179, 'other')]:
        start = second * RATE
        sequence[start:start + RATE] = _tone(hz, label != 'tone')
        if label == 'door':
            openings.append(start + RATE // 4)
    hop = RATE // 50
    blocks = (sequence[i:i + hop] for i in range(0, len(sequence), hop))
    return evaluate([_tone(175, True)], [_tone(720)], blocks, openings, margin=margin)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Replay a fixed synthetic door sound experiment offline.')
    parser.add_argument('--margin', type=float, default=.2, help='Door separation margin from 0 to 1.')
    args = parser.parse_args(argv)
    if not 0 <= args.margin <= 1:
        parser.error('Use a margin between zero and one.')
    print(json.dumps({'synthetic': True, **example(args.margin)}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
