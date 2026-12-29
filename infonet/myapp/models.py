from decimal import Decimal

from django.core.validators import MaxLengthValidator, MinValueValidator
from django.db import models
from django.utils import timezone


# DOC: shopping_list#history
class ArchivableEntries(models.QuerySet):
    def active(self):
        return self.filter(removed_at__isnull=True)

    def archive(self, method, identity):
        return self.active().update(
            removed_at=timezone.now(), removed_via=method,
            removed_by=identity.author if identity else '',
            removed_device_id=identity.device_id if identity else '',
        )


def addition_metadata(method, identity):
    return {
        'added_via': method,
        'added_by': identity.author if identity else '',
        'added_device_id': identity.device_id if identity else '',
    }


class Item(models.Model):
    class Classification(models.TextChoices):
        RULE = 'rule', 'Local rules'
        PENDING = 'pending', 'Awaiting AI'
        LLM = 'llm', 'LLM'
        DISABLED = 'disabled', 'AI disabled'
        LIMITED = 'limited', 'AI limit reached'
        FAILED = 'failed', 'AI failed'

    class AddedVia(models.TextChoices):
        MANUAL = 'manual', 'Shopping list'
        PLANNER = 'planner', 'Meal planner'
        DEMO = 'demo', 'Demo seed'

    class RemovedVia(models.TextChoices):
        REMOVE = 'remove', 'Remove item'
        CLEAR = 'clear', 'Clear list'
        EXPORT_CLEAR = 'export_clear', 'Smart export and clear'

    content = models.TextField(validators=[MaxLengthValidator(500)])
    created_at = models.DateTimeField(auto_now_add=True)
    category = models.CharField(max_length=32, default='Other')
    category_input = models.CharField(max_length=500, blank=True)
    classification = models.CharField(max_length=16, choices=Classification, blank=True)
    automatic_category = models.CharField(max_length=32, blank=True)
    classified_at = models.DateTimeField(null=True, blank=True)
    added_via = models.CharField(max_length=16, choices=AddedVia, blank=True)
    added_by = models.CharField(max_length=64, blank=True)
    added_device_id = models.CharField(max_length=64, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_via = models.CharField(max_length=16, choices=RemovedVia, blank=True)
    removed_by = models.CharField(max_length=64, blank=True)
    removed_device_id = models.CharField(max_length=64, blank=True)
    objects = ArchivableEntries.as_manager()

    class Meta:
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['created_at', 'id'], condition=models.Q(removed_at__isnull=True),
                         name='shopping_active_items'),
        ]

    def __str__(self):
        return self.content


# DOC: shopping_list#category-corrections
class CategoryChange(models.Model):
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='category_changes')
    old_category = models.CharField(max_length=32)
    new_category = models.CharField(max_length=32)
    changed_at = models.DateTimeField(auto_now_add=True)
    changed_by = models.CharField(max_length=64, blank=True)
    device_id = models.CharField(max_length=64, blank=True)


# DOC: household_projects#data-contract
class HouseholdProject(models.Model):
    TYPE_CHOICES = [
        ('maintenance', 'Maintenance'),
        ('repair', 'Repair'),
        ('cleaning', 'Cleaning'),
        ('organization', 'Organization'),
        ('app_tech_idea', 'App/Tech Idea'),
        ('ama', 'AMA'),
        ('other', 'Other'),
    ]
    URGENCY_CHOICES = [(1, 'Low'), (2, 'Normal'), (3, 'High'), (4, 'Urgent')]

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, validators=[MaxLengthValidator(10000)])
    project_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='other')
    urgency = models.PositiveSmallIntegerField(choices=URGENCY_CHOICES, default=2)
    scheduled_start = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    assignees = models.JSONField(default=list, blank=True)
    estimated_days = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.1'))],
    )
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, editable=False)
    completed_by = models.CharField(max_length=64, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [
            'is_completed', '-urgency',
            models.F('scheduled_start').asc(nulls_last=True), '-created_at', '-pk',
        ]

    def __str__(self):
        return self.name


# DOC: household_projects#comments
class ProjectComment(models.Model):
    project = models.ForeignKey(HouseholdProject, related_name='comments', on_delete=models.CASCADE)
    body = models.TextField(validators=[MaxLengthValidator(4000)])
    author = models.CharField(max_length=64, editable=False)
    device_id = models.CharField(max_length=64, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']
        constraints = [models.CheckConstraint(condition=~models.Q(author=''),
                                              name='project_comment_author_not_empty')]


class Recipe(models.Model):
    PROTEIN_CHOICES = [
        ('beef', 'Beef'),
        ('chicken', 'Chicken'),
        ('pork', 'Pork'),
        ('fish', 'Fish'),
        ('veggie', 'Veggie'),
        ('tofu', 'Tofu'),
    ]

    FREQUENCY_CHOICES = [
        (1, 'Normal'),
        (2, 'Often (2x per rotation)'),
        (3, 'Favorite (3x per rotation)'),
    ]

    name = models.CharField(max_length=200)
    protein_type = models.CharField(max_length=20, choices=PROTEIN_CHOICES)
    ingredients = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now, null=True)
    added_via = models.CharField(max_length=16, blank=True)
    added_by = models.CharField(max_length=64, blank=True)
    added_device_id = models.CharField(max_length=64, blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edited_by = models.CharField(max_length=64, blank=True)
    edited_device_id = models.CharField(max_length=64, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_via = models.CharField(max_length=16, blank=True)
    removed_by = models.CharField(max_length=64, blank=True)
    removed_device_id = models.CharField(max_length=64, blank=True)
    objects = ArchivableEntries.as_manager()
    frequency = models.PositiveSmallIntegerField(
        choices=FREQUENCY_CHOICES,
        default=1,
        help_text='How many times this recipe appears per rotation cycle.',
    )

    def __str__(self):
        return self.name


# DOC: meal_planner#history
class MealPlan(models.Model):
    class AddedVia(models.TextChoices):
        GENERATE = 'generate', 'Generate meals'
        SWAP = 'swap', 'Manual selection'
        SKIP = 'skip', 'Insert skip day'
        SHIFT = 'shift', 'Shift for skip day'
        EXCHANGE = 'exchange', 'Swap two dates'

    class RemovedVia(models.TextChoices):
        RANGE = 'range', 'Clear date range'
        FUTURE = 'future', 'Remove all future meals'
        ALL = 'all', 'Remove all meals'
        REGENERATE = 'regenerate', 'Regenerate meals'
        SWAP = 'swap', 'Manual selection'
        SHIFT = 'shift', 'Shift for skip day'
        RECIPE_DELETE = 'recipe_delete', 'Delete recipe'
        EXCHANGE = 'exchange', 'Swap two dates'

    PLAN_TYPE_CHOICES = [
        ('generated', 'Generated'),
        ('manual', 'Manual Override'),
        ('skip', 'Skip Day'),
    ]

    date = models.DateField()
    recipe = models.ForeignKey(Recipe, null=True, blank=True, on_delete=models.SET_NULL)
    recipe_name = models.CharField(max_length=200, blank=True)
    shifted_from = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    plan_type = models.CharField(max_length=20, choices=PLAN_TYPE_CHOICES, default='generated')
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    added_via = models.CharField(max_length=16, choices=AddedVia, blank=True)
    added_by = models.CharField(max_length=64, blank=True)
    added_device_id = models.CharField(max_length=64, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_via = models.CharField(max_length=16, choices=RemovedVia, blank=True)
    removed_by = models.CharField(max_length=64, blank=True)
    removed_device_id = models.CharField(max_length=64, blank=True)
    objects = ArchivableEntries.as_manager()

    class Meta:
        ordering = ['date']
        constraints = [
            models.UniqueConstraint(fields=['date'], condition=models.Q(removed_at__isnull=True),
                                    name='meal_active_date'),
        ]

    def __str__(self):
        if self.plan_type == 'skip':
            return f"{self.date}: Skip Day"
        name = self.recipe_name if self.removed_at else (self.recipe.name if self.recipe else '')
        return f"{self.date}: {name or 'No recipe'}"


# DOC: security#persistent-state
class SecurityState(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    minute = models.BigIntegerField(default=0)
    writes = models.PositiveIntegerField(default=0)
    heavy = models.PositiveIntegerField(default=0)
    ai_day = models.BigIntegerField(default=0)
    ai_attempts = models.PositiveIntegerField(default=0)
    ai_owner = models.CharField(max_length=32, blank=True, default='')
    ai_until = models.FloatField(default=0)


# DOC: workouts#storage
class Workout(models.Model):
    class Focus(models.TextChoices):
        PUSH = 'push', 'Push'
        PULL = 'pull', 'Pull'
        LEGS = 'legs', 'Legs'

    LEGACY_FOCUSES = [('full', 'Full body'), ('upper', 'Upper body'), ('lower', 'Lower body')]

    athlete = models.CharField(max_length=64)
    focus = models.CharField(max_length=5, choices=[*Focus.choices, *LEGACY_FOCUSES])
    mix = models.PositiveSmallIntegerField()
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True)
    lifts = models.JSONField()
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        indexes = [models.Index(fields=['athlete', '-finished_at'], name='workout_history')]
        constraints = [
            models.UniqueConstraint(fields=['athlete'], condition=models.Q(finished_at__isnull=True),
                                    name='one_active_workout'),
        ]


# DOC: workouts#sharing-gym-wins
class WorkoutTVShare(models.Model):
    athlete = models.CharField(max_length=64, unique=True)


# DOC: home_control#storage
class HomeState(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    paused = models.BooleanField(default=False)
    hold_until = models.DateTimeField(null=True)
    retention = models.PositiveSmallIntegerField(default=30)
    worker_seen = models.DateTimeField(null=True)
    signals = models.JSONField(default=dict)


class HomeLight(models.Model):
    key = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=48)
    room = models.CharField(max_length=40)
    is_on = models.BooleanField(null=True)
    brightness = models.PositiveSmallIntegerField(null=True)
    observed = models.DateTimeField(null=True)


class HomeScene(models.Model):
    name = models.CharField(max_length=48, unique=True)
    levels = models.JSONField()
    binding = models.CharField(max_length=64)


class HomeRule(models.Model):
    name = models.CharField(max_length=48, unique=True)
    trigger = models.CharField(max_length=24)
    source = models.CharField(max_length=80, blank=True)
    door = models.CharField(max_length=32, blank=True)
    start = models.TimeField()
    end = models.TimeField(null=True)
    days = models.JSONField()
    scene = models.CharField(max_length=48)
    options = models.JSONField(default=dict)
    mode = models.CharField(max_length=12, default='observe')
    binding = models.CharField(max_length=64)
    last_match = models.DateTimeField(null=True)
    modified = models.DateTimeField(default=timezone.now)


class HomeListener(models.Model):
    node = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=48)
    scopes = models.JSONField(default=list)
    history = models.BooleanField(default=False)
    sample = models.JSONField(default=dict)
    seen = models.DateTimeField(null=True)


class HomeEvent(models.Model):
    at = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.CharField(max_length=64)
    detail = models.CharField(max_length=200)
    status = models.CharField(max_length=16)
    command = models.JSONField(default=dict)
    binding = models.CharField(max_length=64, blank=True)


# DOC: home_discovery#storage
class HomeHueLight(models.Model):
    key = models.CharField(max_length=32, primary_key=True)
    identifier = models.CharField(max_length=36)
    binding = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['binding', 'identifier'], name='home_hue_resource'),
        ]


# DOC: home_devices#records
class HomeDevice(models.Model):
    code = models.SlugField(max_length=48, unique=True)
    name = models.CharField(max_length=64)
    kind = models.CharField(max_length=16)
    listener = models.ForeignKey(HomeListener, null=True, blank=True, on_delete=models.SET_NULL)
    channel = models.CharField(max_length=8, blank=True)
    light = models.CharField(max_length=32, blank=True)
    binding = models.CharField(max_length=64, blank=True)
    specs = models.CharField(max_length=240, blank=True)
    room = models.CharField(max_length=40, blank=True)
    position = models.CharField(max_length=200, blank=True)
    direction = models.CharField(max_length=120, blank=True)
    notes = models.CharField(max_length=320, blank=True)
    x_cm = models.IntegerField(null=True, blank=True)
    y_cm = models.IntegerField(null=True, blank=True)
    z_cm = models.IntegerField(null=True, blank=True)
    yaw = models.IntegerField(null=True, blank=True)
    pitch = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=12)
    as_of = models.DateField(null=True, blank=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['listener', 'channel'], condition=models.Q(kind='speaker'),
                                    name='home_speaker_channel'),
        ]
