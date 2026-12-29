"""Optional isolated Chromium checks. DOC: home_control#verification"""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
from wsgiref.simple_server import WSGIRequestHandler, make_server


ROOT = Path(__file__).resolve().parents[1]


def serve(demo=False):
    for key in list(os.environ):
        if key.upper().startswith(('DEN_', 'OPENROUTER_')):
            del os.environ[key]
    sys.path.insert(0, str(ROOT / 'infonet'))
    with tempfile.TemporaryDirectory(prefix='den-control-browser-') as data:
        os.environ.update(DEN_ENV='development', DEN_DATA_DIR=data, DEN_AI_ENABLED='0',
                          DJANGO_SETTINGS_MODULE='infonet.settings')
        from django.contrib.staticfiles.handlers import StaticFilesHandler
        from django.core.management import call_command
        from django.core.servers.basehttp import ThreadedWSGIServer
        from django.core.wsgi import get_wsgi_application
        from django.db import connections

        app = StaticFilesHandler(get_wsgi_application())
        call_command('migrate', interactive=False, verbosity=0)
        if demo:
            call_command('seed_demo', stdout=sys.stderr)
        connections.close_all()

        class QuietHandler(WSGIRequestHandler):
            def log_message(self, *args):
                pass

        with make_server('127.0.0.1', 0, app, server_class=ThreadedWSGIServer, handler_class=QuietHandler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            print(server.server_port, flush=True)
            sys.stdin.read()
            server.shutdown()
            worker.join()


@contextmanager
def isolated_server(python, demo=False):
    command = [python, '-B', '-c', f'from check_home_browser import serve; serve({bool(demo)})']
    with subprocess.Popen(command, cwd=ROOT / 'scripts', text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            port = process.stdout.readline().strip()
            if not port.isdecimal():
                raise RuntimeError('Could not start isolated Django server. Check --django-python.')
            yield 'http://127.0.0.1:' + port
        finally:
            process.stdin.close()
            process.wait(timeout=10)
        if process.returncode:
            raise RuntimeError('Isolated Django server failed.')


def layout(page):
    page.wait_for_load_state()
    sizes = page.evaluate('''async () => {
        await document.fonts.ready;
        return [innerWidth, document.documentElement.scrollWidth];
    }''')
    assert sizes[1] <= sizes[0], f'Overflow at {page.url} ({sizes[1]}px on {sizes[0]}px)'


# DOC: responsive_layout#table-filters
def table_filters(browser, origin):
    for fallback, width, height in [(True, 768, 1024), (True, 1024, 768), (False, 768, 1024)]:
        page = browser.new_page(viewport={'width': width, 'height': height}, has_touch=True, is_mobile=True)
        page.set_default_timeout(5000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
        if fallback:
            page.add_init_script('delete HTMLElement.prototype.showPopover; delete HTMLElement.prototype.hidePopover')
        try:
            for path, selector, query in [('shopping', '.column-filter', 'Rice'),
                                          ('recipes', '[data-quick-filter=protein]', 'Chicken'),
                                          ('projects', '[data-quick-filter=type]', 'Repair')]:
                page.goto(f'{origin}/{path}/')
                layout(page)
                trigger = page.locator(selector).first
                menu = page.locator('.column-menu:visible')
                rows = page.locator('tbody tr:visible')
                total = rows.count()
                assert total > 1 and menu.count() == 0
                trigger.tap()
                menu.locator('input[type=search]').fill(query)
                assert menu.locator('.filter-options label:visible').count() == 1
                assert (menu.get_attribute('popover') is None) == fallback
                menu.get_by_text('Apply').tap()
                assert rows.count() == 1 and menu.count() == 0
                assert trigger.evaluate('button => button === document.activeElement')
                trigger.tap()
                menu.locator('.select-all').tap()
                menu.get_by_text('Cancel').tap()
                assert rows.count() == 1 and menu.count() == 0
                trigger.tap()
                page.keyboard.press('Escape')
                assert menu.count() == 0
                trigger.tap()
                page.locator('h1').tap()
                assert menu.count() == 0
                page.locator('[data-clear-filters]').tap()
                assert rows.count() == total and not errors, errors
            print(f'Passed table filters {width}x{height} (fallback={fallback})', flush=True)
        finally:
            page.close()


def lighting_studio(page):
    panel = page.locator('#lighting')
    panel.get_by_role('button', name='Living room', exact=True).click()
    assert panel.locator('#ld-count').inner_text() == '4 lights'
    panel.locator('[data-tone="#00c7bc"]').click()
    panel.locator('#ld-second').select_option('#ff368a')
    panel.locator('#ld-level').fill('49')
    assert '49%' in panel.locator('output').inner_text()
    panel.get_by_role('button', name='Apply pair').click()
    panel.get_by_text('Practice only', exact=False).wait_for()
    panel.locator('#ld-save').click()
    for i, value in enumerate(['#00c7bc', '#ff368a'] * 2, 1):
        assert page.locator(f'select[name=color_a{i}]').input_value() == value
        assert page.locator(f'input[name=level_a{i}]').input_value() == '49'
    assert page.locator('input[name=level_b1]').input_value() == ''
    page.locator('main a').first.click()
    page.locator('main header a').click()
    panel.locator('#ld-lamp').select_option('bulb-b1')
    assert panel.locator('#ld-pair').is_hidden()
    panel.locator('[data-mode=whites]').click()
    panel.locator('[data-tone="2700"]').click()
    panel.get_by_role('button', name='Apply Warm').click()
    panel.get_by_text('Practice only', exact=False).wait_for()
    panel.locator('[data-mode=effects]').click()
    panel.locator('[data-kind=flash]').click()
    assert panel.locator('#ld-warning').is_visible()
    panel.locator('[data-kind=custom]').click()
    panel.locator('#ld-clear').click()
    assert panel.locator('#ld-play').is_disabled()
    for tone in ['#ff1729', '5000', '#2546ff']:
        panel.locator(f'[data-pick="{tone}"]').click()
    assert 'Red → White → Blue' in panel.locator('#ld-order').inner_text()
    panel.locator('#ld-blend').select_option('wave')
    panel.locator('#ld-watch').click()
    panel.get_by_text('Preview · 1/6').wait_for()
    panel.locator('#ld-end-preview').click()
    panel.locator('#ld-play').click()
    panel.get_by_text('Practice only · Your sequence', exact=False).wait_for()
    layout(page)
    page.reload()


def lighting(page):
    assert 'Practice' in page.locator('.hc-band').inner_text()
    assert page.locator('.hc-bulb').count() == 8
    lighting_studio(page)
    page.get_by_role('button', name='All on', exact=True).click()
    assert page.locator('.hc-dot.lit').count() == 8
    page.get_by_role('button', name='Turn off A19 1').click()
    bulb = page.locator('.hc-bulb').filter(has=page.locator('#bulb-a1'))
    assert bulb.locator('small').inner_text() == 'Off'
    assert page.locator('.hc-dot.lit').count() == 7
    bulb.get_by_role('slider').fill('42')
    assert bulb.locator('output').inner_text() == '42%'
    bulb.get_by_role('button', name='Set A19 1 brightness').click()
    assert '42%' in bulb.locator('small').inner_text()
    page.get_by_role('button', name='Pause routines for 1 hr').click()
    page.get_by_role('button', name='Resume routines').click()
    layout(page)
    page.get_by_role('link', name='Create scene').click()
    page.locator('input[name=name]').fill('Reading')
    page.locator('input[name=level_a1]').fill('28')
    page.locator('input[name=level_b1]').fill('0')
    layout(page)
    page.get_by_role('button', name='Save scene').click()
    page.locator('main header a').click()
    page.get_by_role('button', name='Reading').click()
    page.reload()
    assert '28%' in bulb.locator('small').inner_text()
    assert page.locator('.hc-dot.lit').count() == 7
    assert page.locator('.hc-bulb').filter(has=page.locator('#bulb-b1')).locator('small').inner_text() == 'Off'
    assert page.locator('#bulb-a2').input_value() == '100'
    page.get_by_role('link', name='Den Admin').click()


def routine(page):
    page.get_by_role('link', name='New routine').click()
    page.locator('input[name=name]').fill('Arrive home')
    page.locator('select[name=trigger]').select_option('arrival:phone')
    page.locator('select[name=door]').select_option('door')
    page.locator('select[name=scene]').select_option(label='Reading')
    assert page.locator('select[name=mode]').input_value() == 'observe'
    layout(page)
    page.get_by_role('button', name='Save routine').click()
    row = page.locator('#routines article')
    assert 'Arrive home' in row.inner_text()
    row.get_by_role('link', name='Test').click()
    when = page.locator('input[name=when]')
    when.fill(when.input_value().split('T')[0] + 'T17:30')
    test = page.get_by_role('button', name='Test without running')
    delay = page.locator('input[name=gap]')
    delay.fill('121')
    test.click()
    assert 'Waiting for a matching signal' in page.locator('.hc-band').inner_text()
    delay.fill('-45')
    test.click()
    assert 'Would record a match for Reading' in page.locator('.hc-band').inner_text()
    page.locator('select[name=case]').select_option('phone')
    test.click()
    assert 'Waiting for a matching signal' in page.locator('.hc-band').inner_text()
    layout(page)
    page.get_by_role('link', name='Edit routine').click()
    page.locator('input[name=name]').fill('Evening lights')
    page.locator('select[name=trigger]').select_option('clock')
    assert page.locator('[data-door]').is_hidden() and page.locator('[data-end]').is_hidden()
    page.locator('select[name=mode]').select_option('run')
    page.get_by_role('button', name='Save routine').click()
    assert 'Evening lights' in row.inner_text() and 'Run routine' in row.inner_text()
    layout(page)
    row.get_by_role('button', name='Remove').click()
    assert row.count() == 0
    page.locator('#lights button[value=delete_scene]').click()
    assert not page.locator('#lights').get_by_text('Reading').count()


def listener(page):
    panel = page.locator('#devices')
    panel.locator('summary').click()
    panel.locator('input[name=name]').fill('Test desktop')
    panel.locator('input[name=node]').fill('test-desktop')
    panel.locator('input[value=activity]').check()
    panel.locator('input[value=door_candidate]').check()
    layout(page)
    panel.get_by_role('button', name='Enroll listener').click()
    assert 'Test desktop' in panel.locator('article').inner_text()
    page.get_by_role('link', name='New routine').click()
    page.locator('select[name=trigger]').select_option('arrival:phone')
    page.locator('select[name=mode]').select_option('run')
    page.locator('select[name=door]').select_option(label='Test desktop · possible door sound (watch only)')
    assert page.locator('[data-sound-note]').is_visible()
    assert page.locator('select[name=mode]').input_value() == 'observe'
    assert page.locator('select[name=mode] option[value=run]:disabled').count() == 1
    layout(page)
    page.locator('select[name=door]').select_option('door')
    assert page.locator('select[name=mode] option[value=run]:enabled').count() == 1
    page.locator('.hc-narrow > a').click()
    panel.get_by_role('button', name='Revoke').click()
    assert panel.locator('article').count() == 0
    page.get_by_role('link', name='Browse content library').click()
    layout(page)
    page.locator('.library-tabs').get_by_text('Den TV').click()
    assert 'Connect a Den TV' in page.locator('.library-note').inner_text()
    layout(page)


def camera_readings(page, origin):
    page.goto(origin + '/control/admin/')
    panel = page.locator('#devices')
    panel.locator('summary').click()
    panel.locator('input[name=name]').fill('Practice PC')
    panel.locator('input[name=node]').fill('demo')
    panel.locator('input[value=room_activity]').check()
    panel.get_by_role('button', name='Enroll listener').click()
    camera = panel.locator('[data-camera-permissions]')
    camera.locator('summary').click()
    assert not camera.locator('input:checked').count()
    for key in ('ambient_light', 'desk_occupancy'):
        camera.locator(f'input[value={key}]').check()
    layout(page)
    camera.get_by_role('button', name='Save camera permissions').click()
    light = panel.locator('[data-camera-scope=ambient_light]')
    desk = panel.locator('[data-camera-scope=desk_occupancy]')
    light.scroll_into_view_if_needed()
    assert 'No recent reading' in light.inner_text() and 'No recent reading' in desk.inner_text()
    url = origin + '/control/listener/'
    token = page.request.get(url).json()['csrfToken']
    headers = {'Origin': origin, 'Referer': url, 'X-CSRFToken': token}
    for sample in ({'room_activity': 'quiet'}, {'ambient_light': 'dim', 'desk_occupancy': 'calibrate'}):
        assert page.request.post(url, form=sample, headers=headers).status == 204
    light.get_by_text('Dim', exact=True).wait_for()
    desk.get_by_text('Needs calibration', exact=True).wait_for()
    panel.get_by_text('No recent activity', exact=True).wait_for()
    layout(page)
    camera.locator('summary').click()
    camera.locator('input[value=ambient_light]').uncheck()
    camera.get_by_role('button', name='Save camera permissions').click()
    assert light.count() == 0
    desk.scroll_into_view_if_needed()
    desk.get_by_text('Needs calibration', exact=True).wait_for()
    permissions = panel.locator('[data-capabilities]')
    permissions.locator('summary').click()
    permissions.locator('input[value=speaker]').check()
    permissions.locator('input[value=sensor_history]').check()
    layout(page)
    permissions.get_by_role('button', name='Save listener preferences').click()
    for route in ('overview', 'checks', 'outputs', 'diagnostics'):
        page.goto(origin + '/control/admin/' + route + '/')
        layout(page)
    page.goto(origin + '/control/admin/')
    panel.get_by_role('button', name='Revoke').click()
    assert panel.locator('article').count() == 0


def phone_arrivals(page, origin):
    page.goto(origin + '/control/')
    page.get_by_role('link', name='Set up phone arrivals').click()
    assert page.get_by_role('link', name='Check enrollment').is_visible()
    assert page.locator('.hc-copy input').input_value() == 'demo'
    layout(page)
    page.goto(origin + '/control/admin/')
    panel = page.locator('#devices')
    panel.locator('summary').click()
    panel.locator('input[name=name]').fill('Preview phone')
    panel.locator('input[name=node]').fill('demo')
    panel.locator('input[value=presence]').check()
    panel.get_by_role('button', name='Enroll listener').click()
    page.goto(origin + '/control/phone/')
    page.get_by_role('button', name='Test connection').click()
    page.get_by_text('Connected to Den. Your status is unchanged.').wait_for()
    assert page.locator('.hc-phone textarea').input_value().startswith('// DOC: phone_ios')
    layout(page)
    page.locator('summary').filter(has_text='Galaxy').click()
    layout(page)
    href = page.get_by_role('link', name='Download Galaxy shortcuts').get_attribute('href')
    assert href == '/control/phone/android/'
    imported = page.request.get(origin + href)
    assert imported.status == 200 and imported.headers['cache-control'] == 'no-store'
    shortcuts = imported.json()['categories'][0]['shortcuts']
    assert [s['name'] for s in shortcuts] == ['Den Test', 'Den Home', 'Den Away']
    page.locator('summary').filter(has_text='Manual setup').click()
    layout(page)
    page.get_by_role('link', name='Check in manually').click()
    page.get_by_role('button', name="I'm away").click()
    page.get_by_role('button', name="I'm home").click()
    page.get_by_role('link', name='Set up phone arrivals').click()
    assert 'Last report · Home' in page.locator('.hc-band').inner_text()
    page.locator('summary').filter(has_text='Stop sharing').click()
    page.get_by_role('button', name='Disconnect this phone').click()
    assert not page.get_by_role('button', name="I'm away").count()


def exercise(browser, origin, width, height):
    phone = width < 992
    context = browser.new_context(viewport={'width': width, 'height': height}, is_mobile=phone,
                                  has_touch=phone, service_workers='block', reduced_motion='reduce')
    errors = []

    def local_only(route):
        if route.request.url.startswith(origin + '/'):
            route.continue_()
        else:
            errors.append('Unexpected external request')
            route.abort()

    context.route('**/*', local_only)
    try:
        page = context.new_page()
        page.set_default_timeout(10000)
        page.on('pageerror', lambda error: errors.append(error.stack or str(error)))
        page.on('response', lambda r: errors.append(f'HTTP {r.status} {r.url}') if r.status >= 400 else None)
        page.on('dialog', lambda dialog: dialog.accept())
        page.goto(origin + '/')
        layout(page)
        shortcut = page.get_by_role('link', name='Open Den TV', exact=True)
        assert shortcut.get_attribute('href') == '/tv/'
        assert shortcut.evaluate('link => link.getBoundingClientRect().height >= 44')
        assert shortcut.evaluate('link => link.getBoundingClientRect().bottom <= innerHeight')
        shortcut.click()
        page.wait_for_selector('#segments progress')
        assert page.locator('#status').text_content() == 'Household'
        page.get_by_role('button', name='Pause slideshow').click()
        kinds = set()
        assert page.locator('#segments > *').count() == 8
        for _ in range(8):
            layout(page)
            kind = page.locator('#slide').get_attribute('class').split()[0]
            kinds.add(kind)
            if kind == 'kind-trivia':
                page.evaluate('() => { cursor.position -= cursor.position % 30000; cursor.position += 14999; tick(true); }')
                assert page.locator('.countdown').text_content() == '1s'
                assert page.locator('.explanation').count() == 0
                page.evaluate('() => { cursor.position++; tick(); }')
                assert page.locator('.explanation').is_visible()
                assert page.locator('.countdown').count() == 0
            page.get_by_role('button', name='Next slide').click()
        assert kinds == {'kind-cat', 'kind-scenery', 'kind-project', 'kind-meals', 'kind-guide', 'kind-trivia'}
        assert page.evaluate('''() => {
            const photos = ["stew", "stew-1", "stew-2"].map(key => ({
                url: document.body.dataset.art + "meals/" + key + ".jpg", alt: "Sample", credit: "Sample"
            }));
            const image = (lap, index = 0) => mealImage({photos}, index, lap).querySelector("img").src;
            return new Set([image(0), image(1), image(2)]).size === 3 &&
                image(0) === image(3) && image(1) === image(0, 1) &&
                mealImage({photos: []}, 0, 0) === null;
        }''')
        assert page.evaluate('''() => Object.keys(seeds).every(kind => {
            const n = library[kind].length;
            const key = i => {
                const card = pick(kind, i);
                return card.question || card.title;
            };
            for (let base = 0; base < 10*n; base += n) {
                const deck = Array.from({length: n}, (_, i) => key(base + i));
                if (new Set(deck).size !== n || deck[n-1] === key(base+n)) return false;
            }
            return true;
        })''')
        assert page.get_by_role('button', name='Play slideshow').is_visible()
        page.get_by_role('button', name='Go live').click()
        assert page.locator('#live').get_attribute('aria-pressed') == 'true'
        page.get_by_role('link', name='Back to Den').click()
        page.wait_for_url(origin + '/')
        if phone:
            page.get_by_role('button', name='Toggle navigation').click()
        layout(page)
        tv = page.locator('.navbar').get_by_role('link', name='Den TV', exact=True)
        assert tv.is_visible() and tv.get_attribute('href') == '/tv/'
        assert tv.evaluate('link => link.getBoundingClientRect().right <= innerWidth')
        if phone:
            assert tv.evaluate('link => link.getBoundingClientRect().height >= 44')
        else:
            assert page.locator('.navbar-nav .nav-link').evaluate_all(
                'links => new Set(links.map(link => link.getBoundingClientRect().top)).size === 1')
        control = page.locator('.navbar').get_by_role('link', name='Control', exact=True)
        assert control.evaluate('link => link.getBoundingClientRect().right <= innerWidth')
        control.click()
        layout(page)
        if width != 992:
            lighting(page)
            routine(page)
            listener(page)
            if width in (320, 1366):
                camera_readings(page, origin)
            phone_arrivals(page, origin)
        assert not errors, errors
        print(f'Passed {width}x{height}' + (' (navigation)' if width == 992 else ''), flush=True)
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description='Exercise Home Control with preinstalled Playwright Chromium.')
    parser.add_argument('--django-python', type=Path, default=Path(sys.executable),
                        help='Path to the Python executable with the Den dependencies.')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run without Python optimization so assertions are active.')
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            with isolated_server(args.django_python.absolute(), demo=True) as origin:
                table_filters(browser, origin)
            for width, height in [(992, 768), (320, 640), (390, 844), (1366, 768)]:
                with isolated_server(args.django_python.absolute()) as origin:
                    exercise(browser, origin, width, height)
        finally:
            browser.close()


if __name__ == '__main__':
    main()
