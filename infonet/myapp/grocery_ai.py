"""DOC: shopping_list#entry"""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import sysconfig

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .grocery_rules import AISLES, OTHER, rule_category
from .models import Item
from .security import LimitError, acquire_ai, release_ai

WORKER = Path(__file__).with_name('ai_worker.py')
BOOTSTRAP = "import runpy,sys; sys.path.insert(0,sys.argv[1]); runpy.run_path(sys.argv[2],run_name='__main__')"


def classify(names, api_key):
    text = json.dumps(names, ensure_ascii=False)
    if len(text.encode('utf-8')) > 32768:
        raise ValueError('Input limit exceeded.')
    result = subprocess.run(
        [getattr(sys, '_base_executable', sys.executable), '-I', '-X', 'utf8', '-c', BOOTSTRAP,
         sysconfig.get_path('purelib'), str(WORKER)],
        input=json.dumps({'text': text, 'aisles': AISLES, 'key': api_key}),
        text=True, encoding='utf-8', capture_output=True, timeout=30,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True,
    )
    if len(result.stdout.encode('utf-8')) > 32768:
        raise ValueError('Output limit exceeded.')
    labels = json.loads(result.stdout)
    if not isinstance(labels, list) or len(labels) != len(names):
        raise ValueError('Expected one category per item.')
    return [label if isinstance(label, str) and label in AISLES else OTHER for label in labels]


def classification_fields(ingredient):
    aisle = rule_category(ingredient)
    status = Item.Classification.RULE if aisle else Item.Classification.PENDING
    if not aisle and not settings.DEN_AI_ENABLED:
        status = Item.Classification.DISABLED
    return dict(category_input=ingredient, category=aisle or OTHER, automatic_category=aisle or '',
                classification=status, classified_at=timezone.now() if aisle else None)


def categorize_unmatched(entries):
    by_name = defaultdict(list)
    for item, ingredient in entries:
        if item.classification == Item.Classification.PENDING:
            by_name[ingredient].append(item.pk)
    names = list(by_name)
    # Fifteen 500-character names fit the worker's UTF-8 input and completion limits.
    for start in range(0, len(names), 15):
        batch = names[start:start + 15]
        try:
            token = acquire_ai()
        except LimitError:
            remaining = [pk for name in names[start:] for pk in by_name[name]]
            Item.objects.filter(pk__in=remaining).update(classification=Item.Classification.LIMITED)
            return
        try:
            labels = classify(batch, settings.OPENROUTER_API_KEY)
        except (ValueError, OSError, subprocess.SubprocessError):
            ids = [pk for name in batch for pk in by_name[name]]
            Item.objects.filter(pk__in=ids).update(classification=Item.Classification.FAILED, classified_at=timezone.now())
            continue
        finally:
            release_ai(token)
        with transaction.atomic():
            for name, aisle in zip(batch, labels):
                items = Item.objects.filter(pk__in=by_name[name], classification=Item.Classification.PENDING)
                items.active().filter(category_changes__isnull=True).update(category=aisle)
                items.update(automatic_category=aisle, classification=Item.Classification.LLM, classified_at=timezone.now())
