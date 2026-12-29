"""DOC: door_lab#experiment"""
import argparse
from array import array
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import sys
import wave


PROJECT = Path(__file__).resolve().parents[1]
MAX_BYTES = 1024 * 1024
MAX_EXAMPLES = 50


class InvalidExperiment(ValueError):
    pass


def read_clip(path):
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise InvalidExperiment('Use regular WAV files without links.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InvalidExperiment('Each WAV must be at most 1 MiB.')
    with wave.open(BytesIO(raw), 'rb') as wav:
        rate = wav.getframerate()
        frames = wav.getnframes()
        channels = wav.getnchannels()
        if (wav.getsampwidth() != 2 or channels not in (1, 2) or wav.getcomptype() != 'NONE'
                or not 8000 <= rate <= 48000 or frames * 2 < rate or frames > 4 * rate):
            raise InvalidExperiment('Use 0.5–4 second mono or stereo 16-bit PCM clips at 8–48 kHz.')
        pcm = wav.readframes(frames + 1)
        if len(pcm) != frames * 2 * channels:
            raise InvalidExperiment('A WAV contains an incomplete frame or missing data.')
    samples = array('h', pcm)
    if channels == 2:
        samples = array('h', ((left + right) // 2 for left, right in zip(samples[::2], samples[1::2])))
    return rate, samples


# DOC: door_lab#features
def features(samples, rate):
    center = sum(samples) / len(samples)
    signal = [value - center for value in samples]
    step = round(rate * 0.02)
    frames = [sum(x*x for x in signal[i:i+step]) for i in range(0, len(signal), step)]
    energy = sum(frames)
    if not energy:
        raise InvalidExperiment('A clip has no signal after downmixing and centering.')
    peak = frames.index(max(frames))
    offsets = (-10, -3, -1, 2, 4, 10, 25)
    bounds = [0] + [min(len(frames), max(0, peak + n)) for n in offsets] + [len(frames)]
    shape = [math.sqrt(sum(frames[a:b]) / energy) for a, b in zip(bounds, bounds[1:])]

    # Six Haar levels split the signal into seven frequency bands.
    signal.extend([0.] * (-len(signal) % 64))
    previous = energy
    scale = math.sqrt(0.5)
    bands = []
    for _ in range(6):
        pairs = iter(signal)
        signal = [(left + right) * scale for left, right in zip(pairs, pairs)]
        low = sum(x*x for x in signal)
        bands.append(math.sqrt(max(0., previous - low) / energy))
        previous = low
    return shape + bands + [math.sqrt(previous / energy)]


def is_door(vector, templates, margin):
    door = min(math.dist(vector, v) for v in templates['door'])
    other = min(math.dist(vector, v) for v in templates['other'])
    return other - door > margin * (other + door)


def evaluate(directory, margin=0.):
    if not 0 <= margin <= 1:
        raise InvalidExperiment('Use a margin between zero and one.')
    if not directory.is_absolute() or directory.drive.startswith('\\\\'):
        raise InvalidExperiment('Supply an absolute path to a local private folder.')
    root = directory.resolve(strict=True)
    if root.is_relative_to(PROJECT) or PROJECT.is_relative_to(root):
        raise InvalidExperiment('Keep the private dataset separate from the project.')
    seen = set()
    sample_rate = None
    data = {}
    for split in ('train', 'test'):
        data[split] = {}
        for label in ('door', 'other'):
            folder = root / split / label
            if folder.resolve(strict=True) != folder:
                raise InvalidExperiment('Use local folders without links.')
            vectors = []
            for path in folder.iterdir():
                if path.suffix.lower() != '.wav':
                    continue
                if len(vectors) >= MAX_EXAMPLES:
                    raise InvalidExperiment(f'Limit {split}/{label} to {MAX_EXAMPLES} clips.')
                rate, samples = read_clip(path)
                digest = hashlib.sha256(samples).digest()
                if digest in seen:
                    raise InvalidExperiment('Duplicate audio found. Use independent examples.')
                if sample_rate is not None and sample_rate != rate:
                    raise InvalidExperiment('Use a consistent sample rate across all clips.')
                seen.add(digest)
                sample_rate = rate
                vectors.append(features(samples, rate))
            if not vectors:
                raise InvalidExperiment(f'Add at least one example to {split}/{label}.')
            data[split][label] = vectors

    train, test = data['train'], data['test']
    hits = sum(is_door(v, train, margin) for v in test['door'])
    false = sum(is_door(v, train, margin) for v in test['other'])
    return {
        'offline': True, 'margin': margin, 'sample_rate': sample_rate,
        'train_door': len(train['door']), 'train_other': len(train['other']),
        'test_door': len(test['door']), 'test_other': len(test['other']),
        'hits': hits, 'misses': len(test['door']) - hits,
        'false_alarms': false, 'correct_rejections': len(test['other']) - false,
        'recall': hits / len(test['door']), 'false_alarm_rate': false / len(test['other']),
        'precision': hits / (hits + false) if hits + false else None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='Test door sounds using local WAV files only.')
    parser.add_argument('directory', type=Path, help='Private absolute path with train and test door/other folders.')
    parser.add_argument('--margin', type=float, default=0., help='Extra separation required, 0 to 1. Default 0.')
    args = parser.parse_args(argv)
    try:
        result = evaluate(args.directory, args.margin)
    except InvalidExperiment as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, EOFError, wave.Error, RuntimeError):
        print('Check the private folder, margin and WAV requirements in docs/door_lab.md.', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
