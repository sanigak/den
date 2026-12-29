# Relative light and desk appearance

Doc ID `desk_sensor`

## Measurement

`scripts.desk_sensor.Sensor` evaluates a grayscale frame supplied by the
local camera tool. It uses NumPy and the standard library. This module
does not open a camera, write files, contact Den, identify people, locate
faces or train a model in the background. Its outputs describe the view
from one fixed camera. Treat them as estimates. An empty chair, a coat or
a box can resemble an occupied desk. These estimates cannot establish
who is home or whether the apartment is secure.

Pass `update(gray, wall, desk)` a two-dimensional uint8 array with rows
from top to bottom and columns from left to right. Supply both regions
as normalized `(x0, y0, x1, y1)` bounds in 0–1. Coordinates are rounded to
the nearest pixel. Include a smooth, indirectly lit wall patch at least
6 pixels across and high. Avoid windows, screens, direct lamp glare and
places people often pass through. Frame the chair and table edge with
some surroundings, at least 16 pixels across and high.

The sensor averages adjacent blocks within each region. Temporary grids
and samples are discarded after measurement. The wall estimate is the
median of its block averages. A wall outside 3–252, a wall spread above 60
between its 20th and 80th percentiles, or a whole-view standard deviation
below 3 makes the reading uncertain. These checks can catch a covered
lens or a poorly placed patch. They cannot detect all obstructions.

## Calibration

Start with `Sensor()`. Teach each reference with
`learn(kind, frames, wall, desk)`. Pass a list of at least six steady
frames of a single size. To group representative readings, collect them
about half a second apart and let exposure settle first. Each region
must stay within 9 root mean square grayscale units of its first pooled
view. At most 3.5% of pooled values can change by over 22. A failed
lesson raises `ValueError` with guidance and preserves the previous
references. A successful lesson returns `None` and clears recent readings.

* **Light** accepts `dark` and `bright` in either order. The bright wall
  must be at least 22 grayscale units above the dark wall. Autoexposure
  can mask real changes in room light. Try another patch if the difference
  is too small. Keep the lens uncovered during both lessons.
* **Desk** needs both `clear` and `occupied`, also in either order.
  Leave the same chair in place and keep lighting, camera angle and
  furniture fixed. Step out for clear and sit as usual for occupied.
  The wall levels must agree within the larger of 12 grayscale units
  and 18% of the lower reference. Use dim or bright light for both.
  The crop must show contrast and the two states must differ enough.

`learned()` returns the names currently available. `export()` returns
a detached JSON-compatible dictionary. Its numeric values contain a
version, optional wall values, and a small set of desk aggregate statistics.
There are no stored images, grids, pixel locations, histories or identity
fields. Keep calibration private on the originating machine. `Sensor(data)`
validates the exact field names, bounds, finite numeric values and agreement
between references before restoring. See the [schema](schema/desk_sensor.csv).

Reset with `reset('desk')` when the chair or desk box moves. A wall change
also affects desk measurements, so reset both `light` and `desk` when
moving the wall box. Start fresh after changing camera angle, device or
resolution. `reset('history')` clears only smoothing and recent matches.
Call it after capture interruptions since the estimator has no clock.

## Readings

The level is the median of up to three recent brightness percentages.
Until both light references exist it uses the full 0–255 scale. Once
calibrated, the wall readings at dark and bright map to 0 and 100
respectively, with linear interpolation and clamping. A level below 26 is
dark, 26–57 is dim and 58 or higher is bright. This is relative image
brightness. It has no lux interpretation. Ignore the numeric level when
`ambient_light` is unclear. That reading clears both histories.

Desk output stays at `calibrate` until both desk lessons succeed. A
candidate needs an instantaneous level of at least 26, wall value 32–240,
desk mean 22–235 and desk standard deviation at least 6. The same wall
agreement check used in calibration must hold for both desk references.

For desk comparisons subtract the wall value and scale by 128 divided
by wall value, bounded to 0.65–1.6. Pool eleven statistics describing
tone, contrast, center and border contrast, left–right and upper–lower
differences, mirror asymmetry and changes across adjacent pooled values.
Reference values are medians over the lesson, rounded to two decimals.
Each absolute feature difference is divided by its scale in `_SCALES`.
Distance is the larger of their root mean square and 44% of their maximum.
The lesson pair must be separated by at least 0.85. To match a reference,
the nearest distance must be at most 1.1, at most 44% of the lesson
separation and at most 63% of the other distance.

Three consecutive matching updates are required for `clear` or `occupied`.
An ambiguous or unfamiliar scene immediately yields `unclear`. A prolonged
change never becomes a new reference automatically. Changes in clothing,
chair position, shadows or monitor brightness can produce uncertainty or a
wrong match. Verify both views under the actual conditions before relying
on readings. The thresholds are experimental.

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_desk_sensor.py
```

Tests use only generated desk and chair shapes. They check reference order,
motion rejection, exposure changes, smoothing, shifted views, an unfamiliar
object, invalid inputs, profile validation and release of frame references.
These checks do not estimate accuracy on a real camera.
