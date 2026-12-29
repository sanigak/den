# Door sound experiment

Doc ID: `door_lab`

## Experiment

Use this offline experiment to ask whether examples of a front door
opening sound different enough from other household noises to warrant
further testing. It runs on short WAV files already selected by an operator.
The experiment never opens a microphone, connects to a network, saves a model,
sends Den an event or changes the lights. No extra Python libraries are needed.

Use only clips everyone involved agrees to share for the experiment.
Keep the audio outside the project and any cloud-synced folders, on a
private local drive. Avoid conversations and identifying material. Use
consenting volunteers or synthetic background audio to simulate voices.
Remove private samples when the evaluation is finished.

Arrange the clips into four directories below a dedicated private folder.

| Directory | Examples |
| --- | --- |
| `train/door` | The front door opening at different speeds |
| `train/other` | Door closing, nearby thuds, a cabinet opening, simulated chatter, TV |
| `test/door` | New openings from separate occasions |
| `test/other` | New examples of confusable sounds, especially other doors |

Separate whole events before preparing clips. Reusing the same event with
different trimming, volume or padding can inflate the results. Reserve the
test clips until the settings are fixed. Collect a new test set if you
use the old test results to change the margin or choose templates.

Use 1–50 direct `.wav` files per directory with one event per clip. Each
file must be at most 1 MiB, 0.5–4 seconds long, mono or stereo, and
uncompressed 16-bit PCM. Use one sample rate from 8000 to 48000 Hz for
the entire experiment and similar clip durations across classes. The
[Python WAV reader](https://docs.python.org/3/library/wave.html) handles
decoding. Links within the dataset, repeated audio after downmixing,
constant signals and malformed clips fail the run. No filenames appear
in a report or validation error.

For example, from the source root on Windows, with the dataset prepared
under the local application data folder, run

```powershell
python -B scripts/door_lab.py "$env:LOCALAPPDATA\DenDoorLab"
```

## Features

The experiment averages stereo channels, removes the mean and measures
the energy of approximately 20 ms frames. Eight time windows relative to
the highest-energy frame describe the attack and decay. Their cut points
in frames are −10, −3, −1, +2, +4, +10 and +25. Six levels of a Haar
decomposition provide seven more energy measurements at different scales.
Each feature is the square root of its share of the total energy.

The experiment compares each test clip with the closest training example
of each class by Euclidean distance. At the default margin of 0, a door
prediction requires a closer door example. A tie counts as other. To
require more separation, set `--margin` between 0 and 1. The distance
to the closest other example minus the distance to the closest door
example must exceed the margin times the sum of both distances. A margin
of 1 rejects every clip. This setting measures separation and has no
probability interpretation.

## Results

Read the counts first. Misses leave real arrivals unrecognized. False
alarms could turn the lights on unnecessarily. Recall measures the fraction
of door clips caught. The false alarm rate measures the fraction of other
clips mistaken for openings. Precision measures the fraction of door
predictions that were correct and is null if no clip was predicted as a
door. All three fractions depend on the supplied examples. A handful of
clean clips offers little evidence about long periods of background noise.

This test assumes someone already isolated each event. It cannot measure
false alarms per hour, detect who arrived, establish where a sound came
from or prove that a door opened. A nearby door may produce almost the
same signal. Keep the results separate from any automatic action.
See [the input and output contract](schema/door_lab.csv).

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_door_lab.py
```

The tests generate short artificial tones and decaying pulses in a temporary
directory. They verify scoring, held-out mistakes, duplicate rejection,
thresholds and invalid input handling. They provide no estimate of accuracy
in a real household.
