"""DOC: workouts#planning"""
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone


@dataclass(frozen=True)
class Exercise:
    name: str
    group: str
    equipment: str
    low: int = 8
    high: int = 12

    @property
    def unit(self):
        return {'Dumbbells': 'lb each', 'Barbell': 'lb', 'Machine': 'lb on machine',
                'Cable': 'lb on stack', 'Dumbbell': 'lb total'}[self.equipment]

    @property
    def step(self):
        return 2.5 if self.equipment.startswith('Dumbbell') else 5


CATALOG = {
    'squat': Exercise('Back squat', 'Quads', 'Barbell', 6, 10),
    'front_squat': Exercise('Front squat', 'Quads', 'Barbell', 6, 10),
    'goblet': Exercise('Goblet squat', 'Quads', 'Dumbbell'),
    'hack': Exercise('Hack squat', 'Quads', 'Machine'),
    'leg_press': Exercise('Leg press', 'Quads', 'Machine'),
    'extension': Exercise('Leg extension', 'Quads', 'Machine', 10, 15),
    'lunge': Exercise('Reverse lunge · per leg', 'Quads', 'Dumbbells'),
    'split': Exercise('Split squat · per leg', 'Quads', 'Dumbbells'),
    'deadlift': Exercise('Deadlift', 'Posterior chain', 'Barbell', 5, 8),
    'rdl': Exercise('Romanian deadlift', 'Posterior chain', 'Barbell', 6, 10),
    'db_rdl': Exercise('Dumbbell Romanian deadlift', 'Posterior chain', 'Dumbbells'),
    'thrust': Exercise('Hip thrust', 'Glutes', 'Barbell'),
    'glute': Exercise('Glute drive', 'Glutes', 'Machine'),
    'pull_through': Exercise('Cable pull-through', 'Glutes', 'Cable', 10, 15),
    'abduction': Exercise('Hip abduction', 'Glutes', 'Machine', 10, 15),
    'curl_leg': Exercise('Seated leg curl', 'Hamstrings', 'Machine', 10, 15),
    'lying_curl': Exercise('Lying leg curl', 'Hamstrings', 'Machine', 10, 15),
    'calf': Exercise('Standing calf raise', 'Calves', 'Machine', 10, 15),
    'seated_calf': Exercise('Seated calf raise', 'Calves', 'Machine', 10, 15),
    'bench': Exercise('Bench press', 'Chest', 'Barbell', 6, 10),
    'db_bench': Exercise('Dumbbell bench press', 'Chest', 'Dumbbells'),
    'incline': Exercise('Incline dumbbell press', 'Upper chest', 'Dumbbells'),
    'incline_bar': Exercise('Incline bench press', 'Upper chest', 'Barbell', 6, 10),
    'decline': Exercise('Decline bench press', 'Lower chest', 'Barbell', 6, 10),
    'chest': Exercise('Chest press', 'Chest', 'Machine'),
    'fly': Exercise('Pec deck fly', 'Chest', 'Machine', 10, 15),
    'row': Exercise('Seated cable row', 'Mid-back', 'Cable'),
    'bar_row': Exercise('Bent-over row', 'Mid-back', 'Barbell'),
    'db_row': Exercise('Chest-supported row', 'Mid-back', 'Dumbbells'),
    'machine_row': Exercise('Seated machine row', 'Mid-back', 'Machine'),
    'pulldown': Exercise('Lat pulldown', 'Lats', 'Cable'),
    'neutral': Exercise('Neutral-grip pulldown', 'Lats', 'Cable'),
    'ohp': Exercise('Overhead press', 'Front delts', 'Barbell', 6, 10),
    'db_press': Exercise('Seated shoulder press', 'Front delts', 'Dumbbells'),
    'machine_press': Exercise('Shoulder press', 'Front delts', 'Machine'),
    'lateral': Exercise('Lateral raise', 'Shoulders', 'Dumbbells', 10, 15),
    'rear': Exercise('Reverse pec deck', 'Rear delts', 'Machine', 10, 15),
    'face': Exercise('Face pull', 'Rear delts', 'Cable', 10, 15),
    'pushdown': Exercise('Rope pushdown', 'Triceps', 'Cable', 10, 15),
    'overhead': Exercise('Overhead triceps extension', 'Triceps', 'Cable', 10, 15),
    'hammer': Exercise('Hammer curl', 'Brachialis', 'Dumbbells', 10, 15),
    'curl': Exercise('Dumbbell curl', 'Biceps', 'Dumbbells', 10, 15),
    'cable_curl': Exercise('Cable curl', 'Biceps', 'Cable', 10, 15),
    'arnold': Exercise('Arnold press', 'Front delts', 'Dumbbells'),
    'high_fly': Exercise('Low-to-high cable fly · per side', 'Upper chest', 'Cable', 10, 15),
    'low_fly': Exercise('High-to-low cable fly · per side', 'Lower chest', 'Cable', 10, 15),
    'close_bench': Exercise('Close-grip bench press', 'Triceps', 'Barbell'),
    'dip': Exercise('Seated triceps dip', 'Triceps', 'Machine'),
    'bar_pushdown': Exercise('Straight-bar pushdown', 'Triceps', 'Cable', 10, 15),
    'lying_triceps': Exercise('Lying triceps extension', 'Triceps', 'Dumbbells', 10, 15),
    'single_row': Exercise('One-arm row · per side', 'Lats', 'Dumbbell'),
    'straight_pull': Exercise('Straight-arm pulldown', 'Lats', 'Cable', 10, 15),
    'reverse_fly': Exercise('Reverse fly', 'Rear delts', 'Dumbbells', 10, 15),
    'cable_rear': Exercise('Cable reverse fly · per side', 'Rear delts', 'Cable', 10, 15),
    'shrug': Exercise('Dumbbell shrug', 'Upper traps', 'Dumbbells', 10, 15),
    'bar_shrug': Exercise('Barbell shrug', 'Upper traps', 'Barbell', 10, 15),
    'cable_shrug': Exercise('Cable shrug', 'Upper traps', 'Cable', 10, 15),
    'incline_curl': Exercise('Incline curl', 'Biceps', 'Dumbbells', 10, 15),
    'preacher': Exercise('Preacher curl', 'Biceps', 'Machine', 10, 15),
    'rope_curl': Exercise('Rope hammer curl', 'Brachialis', 'Cable', 10, 15),
    'crunch': Exercise('Kneeling cable crunch', 'Core', 'Cable', 10, 15),
    'abs': Exercise('Abdominal crunch', 'Core', 'Machine', 10, 15),
    'pallof': Exercise('Pallof press · per side', 'Core', 'Cable', 10, 15),
}

FOCUS_GROUPS = {
    'push': {'Chest', 'Upper chest', 'Lower chest', 'Front delts', 'Triceps'},
    'pull': {'Mid-back', 'Lats', 'Rear delts', 'Upper traps', 'Biceps', 'Brachialis'},
    'legs': {'Quads', 'Posterior chain', 'Glutes', 'Hamstrings', 'Calves'},
}

FOCUS_SUMMARIES = {
    'push': 'Chest, triceps & shoulder presses',
    'pull': 'Back, biceps, rear delts & traps',
    'legs': 'Deadlifts, quads, glutes, hamstrings & calves',
}

PLANS = {
    'push': [
        ('bench', 'ohp', 'incline', 'dip', 'low_fly', 'overhead', 'pushdown'),
        ('incline_bar', 'db_press', 'close_bench', 'chest', 'fly', 'bar_pushdown', 'lying_triceps'),
        ('decline', 'machine_press', 'db_bench', 'dip', 'high_fly', 'pushdown', 'lying_triceps'),
        ('bench', 'arnold', 'incline_bar', 'dip', 'fly', 'overhead', 'bar_pushdown'),
    ],
    'pull': [
        ('pulldown', 'db_row', 'single_row', 'reverse_fly', 'shrug', 'incline_curl', 'hammer'),
        ('bar_row', 'neutral', 'machine_row', 'face', 'cable_shrug', 'preacher', 'rope_curl'),
        ('row', 'pulldown', 'db_row', 'rear', 'bar_shrug', 'curl', 'rope_curl'),
        ('neutral', 'machine_row', 'single_row', 'cable_rear', 'shrug', 'cable_curl', 'hammer'),
    ],
    'legs': [
        ('deadlift', 'hack', 'leg_press', 'lying_curl', 'abduction', 'extension', 'calf'),
        ('squat', 'rdl', 'split', 'glute', 'curl_leg', 'extension', 'seated_calf'),
        ('deadlift', 'front_squat', 'lunge', 'pull_through', 'curl_leg', 'abduction', 'seated_calf'),
        ('leg_press', 'db_rdl', 'thrust', 'goblet', 'lying_curl', 'extension', 'calf'),
    ],
}


# DOC: workouts#planning
@dataclass(frozen=True)
class Timing:
    minutes: int
    lifts: int
    warmup: int
    opening: int
    opening_minutes: int
    other_minutes: int

    @property
    def transitions(self):
        remaining = self.lifts - self.opening
        return self.minutes - self.warmup - self.opening * self.opening_minutes - remaining * self.other_minutes

    def rest_seconds(self, index):
        if self.minutes == 30:
            return 90 if index < self.opening else 60
        return 150 if index < self.opening else 90


DEFAULT_MINUTES = 90
TIMINGS = {plan.minutes: plan for plan in (
    Timing(30, 3, 5, 1, 9, 7),
    Timing(60, 5, 6, 2, 13, 8),
    Timing(90, 7, 10, 3, 14, 8),
    Timing(120, 9, 10, 3, 14, 10),
    Timing(150, 11, 10, 4, 15, 10),
    Timing(180, 13, 12, 5, 15, 10),
)}
TIMING_BY_SIZE = {plan.lifts: plan for plan in TIMINGS.values()}

# The first three positions cover the short split. Restore the original lifting order.
SHORT_SLOTS = {
    'push': (0, 1, 5, 2, 3),
    'pull': (0, 3, 5, 1, 4),
    'legs': (0, 1, 6, 3, 4),
}

EXTRA_LIFTS = {
    'push': [
        ('machine_press', 'fly', 'lying_triceps', 'decline', 'db_press', 'bar_pushdown'),
        ('high_fly', 'arnold', 'dip', 'db_bench', 'low_fly', 'overhead'),
        ('ohp', 'fly', 'overhead', 'incline', 'arnold', 'bar_pushdown'),
        ('low_fly', 'db_press', 'lying_triceps', 'db_bench', 'high_fly', 'pushdown'),
    ],
    'pull': [
        ('straight_pull', 'face', 'preacher', 'machine_row', 'cable_shrug', 'cable_curl'),
        ('straight_pull', 'rear', 'incline_curl', 'row', 'shrug', 'hammer'),
        ('straight_pull', 'cable_rear', 'preacher', 'single_row', 'cable_shrug', 'incline_curl'),
        ('straight_pull', 'face', 'curl', 'db_row', 'bar_shrug', 'preacher'),
    ],
    'legs': [
        ('split', 'thrust', 'seated_calf', 'goblet', 'curl_leg', 'pull_through'),
        ('leg_press', 'abduction', 'calf', 'lunge', 'lying_curl', 'thrust'),
        ('hack', 'thrust', 'calf', 'split', 'lying_curl', 'extension'),
        ('split', 'abduction', 'seated_calf', 'hack', 'curl_leg', 'glute'),
    ],
}


def plan_keys(focus, mix, timing):
    base = PLANS[focus][mix]
    if timing.lifts < len(base):
        slots = SHORT_SLOTS[focus]
        if focus == 'legs' and mix == 3:
            slots = (0, 1, 6, 2, 4)
        return tuple(base[i] for i in sorted(slots[:timing.lifts]))
    return base + EXTRA_LIFTS[focus][mix][:timing.lifts - len(base)]


def plan_summary(focus, timing):
    if timing.minutes == 30:
        if focus == 'legs':
            return 'Deadlifts, quads & calves'
        if focus == 'pull':
            return 'Back, biceps & rear delts'
    return FOCUS_SUMMARIES[focus]


# DOC: workouts#swaps
MOVEMENTS = (
    {'bench', 'db_bench', 'incline', 'incline_bar', 'decline', 'chest', 'close_bench'},
    {'fly', 'low_fly', 'high_fly'},
    {'ohp', 'db_press', 'machine_press', 'arnold'},
    {'pushdown', 'bar_pushdown'}, {'overhead', 'lying_triceps'}, {'dip', 'close_bench'},
    {'row', 'db_row', 'bar_row', 'machine_row', 'single_row'},
    {'pulldown', 'neutral', 'straight_pull'},
    {'curl', 'incline_curl', 'preacher', 'cable_curl'}, {'hammer', 'rope_curl'},
    {'squat', 'front_squat', 'hack', 'leg_press', 'goblet'}, {'split', 'lunge'},
    {'deadlift', 'rdl', 'db_rdl'}, {'thrust', 'glute', 'pull_through'},
    {'crunch', 'abs'},
)

RELATED_GROUPS = (
    {'Chest', 'Upper chest', 'Lower chest'}, {'Mid-back', 'Lats'},
    {'Biceps', 'Brachialis'}, {'Posterior chain', 'Glutes', 'Hamstrings'},
)


def swap_groups(key, busy):
    first, rest = [], []
    group = CATALOG[key].group
    for other, exercise in CATALOG.items():
        if other in busy or other == key:
            continue
        same_move = any(key in family and other in family for family in MOVEMENTS)
        same_group = exercise.group == group
        related = any(group in family and exercise.group in family for family in RELATED_GROUPS)
        if same_move or same_group or related:
            first.append((not same_move, not same_group, exercise.name, other))
        else:
            rest.append((exercise.group, exercise.name, other))
    return [('Similar muscles', [item[-1] for item in sorted(first)]),
            ('Everything else', [item[-1] for item in sorted(rest)])]


# DOC: workouts#progression
LOAD_FAMILIES = (
    ('bench', 'incline_bar', 'decline', 'close_bench'), ('db_bench', 'incline'),
    ('db_press', 'arnold'), ('high_fly', 'low_fly'), ('bar_pushdown', 'pushdown'),
    ('pulldown', 'neutral'), ('curl', 'incline_curl', 'hammer'), ('rope_curl', 'cable_curl'),
    ('squat', 'front_squat'), ('lunge', 'split'), ('deadlift', 'rdl'),
)


WORK_SETS = 3
MAX_SETS = 8
MAX_LB = 2000
MAX_REPS = 100


def recent_lifts(finished):
    latest = {}
    for workout in finished.only('lifts', 'finished_at').iterator(chunk_size=100):
        for lift in workout.lifts:
            if lift['sets']:
                latest.setdefault(lift['key'], (lift['sets'], workout.finished_at))
    return latest


# DOC: workouts#progression
def target(exercise, sets, finished_at):
    if not sets:
        return None, exercise.low, 'Choose a comfortable weight with a few reps left in reserve.'
    lb = min(s['lb'] for s in sets)
    reps = min(s['reps'] for s in sets)
    if timezone.now() - finished_at > timedelta(days=42):
        start = reduced_load(lb, exercise.step, 90)
        return start, exercise.low, 'Returning after a break. Check this lighter starting weight.'
    if reps < exercise.low:
        return max(0, lb - exercise.step), exercise.low, 'Below the rep range last time. Try a lighter set.'
    if len(sets) < WORK_SETS or any(s['lb'] != lb for s in sets):
        return lb, min(reps, exercise.high), 'Repeat the lightest load before adding reps.'
    if reps < exercise.high:
        return lb, reps + 1, 'Aim for one more rep than your lowest set last time.'
    if lb + exercise.step <= MAX_LB and exercise.step <= lb * 0.1:
        return lb + exercise.step, exercise.low, 'Top of the range on every set. Try one weight step up.'
    return lb, exercise.high, 'Hold here or choose a small increase if available.'


def reduced_load(lb, step, percent):
    rounded = (lb * percent // (100 * step)) * step
    return rounded or int(lb * percent / 50) / 2


def variation_target(key, latest):
    family = next((members for members in LOAD_FAMILIES if key in members), ())
    cutoff = timezone.now() - timedelta(days=42)
    options = []
    for source in family:
        if source not in latest or source == key:
            continue
        sets, date = latest[source]
        if date < cutoff or min(s['reps'] for s in sets) < CATALOG[source].low:
            continue
        weight = reduced_load(min(s['lb'] for s in sets), CATALOG[key].step, 80)
        if weight > 0:
            options.append((date, weight, source))
    if options:
        _, weight, source = max(options)
        return weight, source
    return None, None


def plan_lift(key, latest):
    sets, finished = latest.get(key, ([], None))
    lb, reps, reason = target(CATALOG[key], sets, finished)
    if not sets:
        lb, source = variation_target(key, latest)
        if source:
            reason = f'Starting estimate from {CATALOG[source].name}. Adjust for this variation.'
    return {'key': key, 'lb': lb, 'reps': reps, 'reason': reason, 'sets': [], 'skipped': False}


def next_slot(lifts, after=-1):
    for offset in range(1, len(lifts) + 1):
        index = (after + offset) % len(lifts)
        lift = lifts[index]
        if not lift['skipped'] and len(lift['sets']) < WORK_SETS:
            return index
    return None
