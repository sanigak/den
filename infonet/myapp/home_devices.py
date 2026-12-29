"""DOC: home_devices#records"""
import json

from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from . import home_engine as engine
from .models import HomeDevice, HomeListener
from .security import InputError, ensure_capacity


KINDS = {'computer': 'Computer', 'phone': 'Phone', 'speaker': 'Speaker', 'camera': 'Camera',
         'microphone': 'Microphone', 'display': 'Display', 'player': 'Player', 'light': 'Light',
         'bridge': 'Bridge', 'sensor': 'Sensor', 'other': 'Other'}
STATUS = {'reported': 'Described', 'measured': 'Measured', 'review': 'Needs review', 'unknown': 'Unknown'}
ROUTES = {'full': 'Full output', 'left': 'Left', 'right': 'Right'}
LOCATION = ('room', 'position', 'direction', 'x_cm', 'y_cm', 'z_cm', 'yaw', 'pitch')
LIMIT = 160


class DeviceForm(forms.ModelForm):
    kind = forms.ChoiceField(choices=KINDS.items())
    channel = forms.ChoiceField(required=False, choices=[('', 'No speaker channel'), *ROUTES.items()])
    light = forms.ChoiceField(required=False, label='Den light')
    status = forms.ChoiceField(choices=STATUS.items(), label='Placement status', initial='unknown')
    as_of = forms.DateField(required=False, label='Last observed', input_formats=['%Y-%m-%d'],
                            widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    x_cm = forms.IntegerField(required=False, label='Right (cm)', min_value=-10000, max_value=10000)
    y_cm = forms.IntegerField(required=False, label='Forward (cm)', min_value=-10000, max_value=10000)
    z_cm = forms.IntegerField(required=False, label='Height (cm)', min_value=0, max_value=10000)
    yaw = forms.IntegerField(required=False, label='Heading (°)', min_value=0, max_value=359)
    pitch = forms.IntegerField(required=False, label='Tilt (°)', min_value=-90, max_value=90)

    class Meta:
        model = HomeDevice
        fields = ('code', 'name', 'kind', 'listener', 'channel', 'light', 'specs', *LOCATION,
                  'status', 'as_of', 'notes')
        labels = {'code': 'Permanent ID', 'listener': 'Enrolled device or host PC',
                  'specs': 'Model and specifications', 'position': 'Position in room',
                  'direction': 'Faces toward', 'notes': 'Coverage, obstructions and source'}
        widgets = {key: forms.Textarea(attrs={'rows': 2}) for key in ('specs', 'position', 'notes')}

    def __init__(self, *args, lights, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].disabled = bool(self.instance.pk)
        self.fields['listener'].queryset = HomeListener.objects.order_by('name')
        self.fields['listener'].label_from_instance = lambda pc: f'{pc.name} · #{pc.pk}'
        self.fields['light'].choices = [('', 'No linked light')] + [
            (item.key, f'{item.name} · {item.room}') for item in lights]
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'

    def clean(self):
        data = super().clean()
        for field, value in list(data.items()):
            if isinstance(value, str) and not value.isprintable():
                self.add_error(field, 'Use one line of printable text.')
        kind, pc = data.get('kind'), data.get('listener')
        others = HomeDevice.objects.exclude(pk=self.instance.pk)
        if pc:
            if ('presence' in pc.scopes) != (kind == 'phone') or kind == 'light':
                self.add_error('listener', 'Choose a matching device type or clear the link.')
            if kind in ('phone', 'computer') and others.filter(kind=kind, listener=pc).exists():
                self.add_error('listener', 'This enrollment already has a device record.')
        channel = data.get('channel')
        if bool(channel) != (kind == 'speaker'):
            self.add_error('channel', 'Choose a channel for speakers only.')
        elif kind == 'speaker' and pc:
            used = set(others.filter(listener=pc, kind='speaker').values_list('channel', flat=True))
            if channel in used or 'full' in used or (used and channel == 'full'):
                self.add_error('channel', 'Record one full output or separate left and right speakers per PC.')
        if light := data.get('light'):
            if kind != 'light' or others.filter(light=light, binding=engine.binding()).exists():
                self.add_error('light', 'Choose an unlinked light for a light record only.')
        if data.get('as_of') and data['as_of'] > engine.local(timezone.now()).date():
            self.add_error('as_of', 'Use today or an earlier observation.')
        if data.get('status') == 'measured' and (
                not data.get('as_of') or any(data.get(axis) is None for axis in ('x_cm', 'y_cm', 'z_cm'))):
            self.add_error('status', 'Measured placement needs three coordinates and an observation date.')
        return data


def _save(form):
    record = form.save(commit=False)
    record.binding = engine.binding() if record.light else ''
    if record.pk and record.kind == 'computer' and record.listener_id and set(LOCATION).intersection(form.changed_data):
        HomeDevice.objects.filter(listener=record.listener).exclude(pk=record.pk).update(
            status='review', modified=timezone.now())
    record.save()


def _single(post, allowed):
    if set(post) - {'csrfmiddlewaretoken', *allowed} or any(len(v) != 1 for _, v in post.lists()):
        raise InputError('Send one value for each device field.')


def _distinct(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


# DOC: home_devices#import
@transaction.atomic
def _import(post):
    _single(post, {'records'})
    text = post.get('records', '')
    try:
        rows = json.loads(text, object_pairs_hook=_distinct)
    except (ValueError, RecursionError):
        raise InputError('Use a JSON list with distinct field names.') from None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        raise InputError('Import between 1 and 64 devices.')
    ensure_capacity(HomeDevice.objects.all(), len(rows), LIMIT)
    lights = engine.lights()
    numeric = {'listener', 'x_cm', 'y_cm', 'z_cm', 'yaw', 'pitch'}
    for number, row in enumerate(rows, 1):
        if (not isinstance(row, dict) or set(row) - DeviceForm.base_fields.keys()
                or any(value is not None and type(value) is not str and not (key in numeric and type(value) is int)
                       for key, value in row.items())):
            raise InputError(f'Check the fields on device {number}.')
        if row.get('light') == '@match':
            matches = [lamp.key for lamp in lights if lamp.name == row.get('name') and lamp.room == row.get('room')]
            if len(matches) != 1:
                raise InputError(f'Check the light name and room on device {number}. No records added.')
            row['light'] = matches[0]
        form = DeviceForm(row, lights=lights)
        if not form.is_valid():
            raise InputError(f"Check device {number} ({', '.join(form.errors)}). No records added.")
        _save(form)
    return len(rows)


# DOC: home_devices#inventory
@require_http_methods(['GET', 'POST'])
def inventory(request):
    if request.method == 'POST':
        count = _import(request.POST)
        messages.success(request, f'Added {count} device records.')
        return redirect('control_devices')
    devices = list(HomeDevice.objects.select_related('listener').order_by('room', 'kind', 'name'))
    lights = {light.key: light for light in engine.lights()}
    binding = engine.binding()
    linked, recorded = set(), set()
    for item in devices:
        item.type_name = KINDS[item.kind]
        item.route = ROUTES.get(item.channel)
        item.state = STATUS[item.status]
        if item.kind in ('phone', 'computer'):
            recorded.add(item.listener_id)
        if item.light:
            item.lamp = lights.get(item.light) if item.binding == binding else None
            if item.lamp:
                linked.add(item.light)
            if not item.lamp or item.room != item.lamp.room:
                item.state = STATUS['review']
    missing = [pc for pc in HomeListener.objects.order_by('name') if pc.pk not in recorded]
    unlinked = [lamp for key, lamp in lights.items() if key not in linked]
    return render(request, 'control/devices.html', dict(devices=devices, missing=missing, unlinked=unlinked,
                                                        zone=engine.local(timezone.now()).tzinfo))


@require_http_methods(['GET', 'POST'])
@transaction.atomic
def editor(request, number=None):
    item = get_object_or_404(HomeDevice, pk=number) if number else None
    post = request.POST if request.method == 'POST' else None
    if post is not None and item and post.get('remove') == '1':
        _single(post, {'remove'})
        item.delete()
        messages.success(request, 'Removed the inventory entry. Device permissions are unchanged.')
        return redirect('control_devices')
    if post is not None:
        _single(post, set(DeviceForm.base_fields) - ({'code'} if item else set()))
    lights = engine.lights()
    initial = {}
    if not item:
        for pc in HomeListener.objects.all():
            if str(pc.pk) == request.GET.get('listener'):
                initial.update(listener=pc, name=pc.name, kind='phone' if 'presence' in pc.scopes else 'computer')
        for lamp in lights:
            if lamp.key == request.GET.get('light'):
                initial = dict(light=lamp.key, name=lamp.name, room=lamp.room, kind='light')
    elif item.light and item.binding != engine.binding():
        initial['light'] = ''
    form = DeviceForm(post, instance=item, lights=lights, initial=initial)
    if post is not None and form.is_valid():
        if not item:
            ensure_capacity(HomeDevice.objects.all(), 1, LIMIT)
        _save(form)
        messages.success(request, 'Device record saved.')
        return redirect('control_devices')
    return render(request, 'control/device.html', dict(form=form, item=item), status=400 if post is not None else 200)
