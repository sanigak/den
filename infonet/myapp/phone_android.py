"""DOC: phone_android#bundle"""
import json
import re


_LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
_TAILNET = re.compile(rf'https://{_LABEL}\.{_LABEL}\.ts\.net')
_PREVIEW = re.compile(r'http://127\.0\.0\.1:([1-9][0-9]{3,4})')


# DOC: phone_android#requests
_SCRIPT = """(function (origin, path, report) {
    function request(url, options) {
        options.followRedirects = false;
        const result = sendHttpRequest(url, options);
        if (result.status !== 'success' || result.response.statusCode !== 200) {
            const status = result.response && result.response.statusCode;
            if (status === 403 || status === 404) {
                showToast('Den rejected this shortcut. Check phone enrollment and import it again.');
            } else {
                showToast('Den could not confirm the request. Check Tailscale and run Den Test.');
            }
            return null;
        }
        return result.response;
    }
    try {
        const listener = origin + '/control/listener/';
        const initial = request(listener, {method: 'GET'});
        if (!initial) return;
        const token = JSON.parse(initial.body).csrfToken;
        const cookies = initial.cookies.csrftoken;
        if (typeof token !== 'string' || !/^[A-Za-z0-9]{64}$/.test(token) ||
            !Array.isArray(cookies) || cookies.length !== 1 ||
            typeof cookies[0] !== 'string' || !/^[A-Za-z0-9]{32}$/.test(cookies[0])) {
            throw new Error();
        }
        const response = request(origin + path, {
            method: 'POST', body: '',
            headers: {
                'Content-Type': 'application/json',
                'Cookie': 'csrftoken=' + cookies[0],
                'X-CSRFToken': token, 'Origin': origin, 'Referer': listener
            }
        });
        if (!response) return;
        const data = JSON.parse(response.body);
        if (data.ok !== true || data.report !== report || typeof data.changed !== 'boolean' ||
            (report === 'test' && data.changed)) {
            throw new Error();
        }
        if (report === 'test') showToast('Connected to Den. Your home or away status is unchanged.');
    } catch (error) {
        showToast('Den could not verify the reply. Open Phone setup and run Den Test.');
    }
})(%s, %s, %s);"""


def bundle(origin, number):
    if not isinstance(origin, str) or not _TAILNET.fullmatch(origin):
        port = _PREVIEW.fullmatch(origin) if isinstance(origin, str) else None
        if not port or not 1024 <= int(port[1]) <= 65535:
            raise ValueError('Expected a Den HTTPS origin or a local preview.')
    if type(number) is not int or not 1 <= number <= 9223372036854775807:
        raise ValueError('Expected a phone enrollment number.')
    shortcuts = []
    for action in ('test', 'home', 'away'):
        path = f'/control/phone/{number}/{action}/'
        script = _SCRIPT % (json.dumps(origin), json.dumps(path), json.dumps(action))
        shortcuts.append({
            'name': 'Den ' + action.title(), 'executionType': 'scripting', 'codeOnPrepare': script,
            'excludeFromHistory': True, 'excludeFromFileSharing': True, 'launcherShortcut': True,
            'waitForInternet': False, 'acceptCookies': False, 'followRedirects': False,
        })
    return {'version': 92, 'compatibilityVersion': 90,
            'categories': [{'name': 'Den arrivals', 'shortcuts': shortcuts}]}
