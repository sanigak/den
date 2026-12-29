// DOC: phone_android#verification
'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const vm = require('node:vm');

const origin = 'https://example.den-test.ts.net';
const listener = origin + '/control/listener/';
const script = `from phone_android import bundle; import json; print(json.dumps(bundle("${origin}", 7)))`;
const data = JSON.parse(execFileSync('python', ['-B', '-c', script], {
    cwd: path.join(__dirname, '..', 'infonet', 'myapp'), encoding: 'utf8',
}));

function simulate(action, responses) {
    const calls = [];
    const notices = [];
    const item = data.categories[0].shortcuts.find(entry => entry.name.toLowerCase() === 'den ' + action);
    vm.runInNewContext(item.codeOnPrepare, {
        sendHttpRequest(url, options) {
            calls.push({url, ...options});
            return responses.shift();
        },
        showToast(message) {
            notices.push(message);
        },
    }, {timeout: 1000});
    return {calls, notices};
}

const token = 'X'.repeat(64);
const cookie = 'Y'.repeat(32);
const ok = (data, cookies = {}) => ({
    status: 'success', response: {statusCode: 200, body: JSON.stringify(data), cookies},
});
const first = ok({csrfToken: token}, {csrftoken: [cookie], other: ['never-forward']});
for (const action of ['test', 'home', 'away']) {
    const last = ok({ok: true, report: action, changed: action !== 'test'});
    const {calls, notices} = simulate(action, [first, last]);
    assert.equal(calls.length, 2);
    assert.deepEqual(calls[0], {url: listener, method: 'GET', followRedirects: false});
    assert.equal(calls[1].method, 'POST');
    assert.equal(calls[1].url, origin + '/control/phone/7/' + action + '/');
    assert.equal(calls[1].body, '');
    assert.equal(calls[1].followRedirects, false);
    assert.deepEqual({...calls[1].headers}, {
        'Content-Type': 'application/json', Cookie: 'csrftoken=' + cookie,
        'X-CSRFToken': token, Origin: origin, Referer: listener,
    });
    assert.equal(notices.length, action === 'test' ? 1 : 0);
    if (action === 'test') assert.match(notices[0], /Connected to Den/);
}
for (const bad of [
    {status: 'networkError', response: null},
    {status: 'httpError', response: {statusCode: 403}},
    {status: 'success', response: {statusCode: 302}},
    {status: 'success', response: {statusCode: 200, body: 'not-json'}},
    ok({csrfToken: 'invalid'}, {csrftoken: [cookie]}),
    ok({csrfToken: token}, {csrftoken: [cookie, cookie]}),
    ok({csrfToken: token}, {csrftoken: ['invalid']}),
    ok({csrfToken: token}),
]) {
    const {calls, notices} = simulate('home', [bad]);
    assert.equal(calls.length, 1);
    assert.equal(notices.length, 1);
}
for (const bad of [
    {status: 'networkError', response: null},
    {status: 'httpError', response: {statusCode: 429}},
    ok({ok: true, report: 'test', changed: true}),
    ok({ok: true, report: 'home', changed: false}),
    ok({ok: false, report: 'test', changed: false}),
    ok({ok: true, report: 'test'}),
]) {
    const {calls, notices} = simulate('test', [first, bad]);
    assert.equal(calls.length, 2);
    assert.equal(notices.length, 1);
    assert.doesNotMatch(notices[0], /Connected to Den/);
}
console.log('Den phone scripts passed with simulated HTTP responses.');
