// DOC: phone_ios#verification
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const file = path.join(__dirname, '../infonet/myapp/templates/control/phone_ios.txt');
const source = fs.readFileSync(file, 'utf8');
const origin = 'https://example.test.ts.net';
const token = 'a'.repeat(64);
const cookie = 'b'.repeat(32);

async function check({input, texts, extension = false, manual = false, base = origin, id = '7',
    changed = false, alter, fail, report = manual ? 'test' : input}) {
    const calls = [];
    const outputs = [];
    class Request {
        constructor(url) {
            this.url = url;
            this.method = 'GET';
            calls.push(this);
        }
        async loadString() {
            this.response = {
                url: this.url, statusCode: 200, headers: {'Content-Type': 'application/json; charset=utf-8'},
                cookies: [{name: 'other', value: 'omit'}, {name: 'csrftoken', value: cookie}],
            };
            const content = this.method === 'GET' ? {csrfToken: token} : {ok: true, report, changed};
            const override = alter && alter(this, content);
            return typeof override === 'string' ? override : JSON.stringify(content);
        }
    }
    const template = source.replaceAll('{{ origin }}', base).replaceAll('{{ phone.pk }}', id);
    const script = new vm.Script('(async () => {\n' + template + '\n})()');
    const run = script.runInNewContext({
        Request, config: {runsInApp: manual, runsInActionExtension: extension},
        args: {shortcutParameter: input, plainTexts: texts},
        QuickLook: {present(value) { outputs.push(['preview', value]); }},
        Script: {setShortcutOutput(value) { outputs.push(['shortcut', value]); },
            complete() { outputs.push('done'); }},
    });
    if (fail !== undefined) {
        await assert.rejects(run, error => {
            assert.match(error.message, /^(Den could not confirm|Copy a new script|Set the shortcut parameter)/);
            for (const hidden of [token, cookie, base, 'secret']) assert(!error.message.includes(hidden));
            return true;
        });
        assert.equal(calls.length, fail);
        assert.equal(outputs.length, 0);
        return;
    }
    await run;
    assert.equal(calls.length, 2);
    const [get, post] = calls;
    assert.equal(get.url, base + '/control/listener/');
    assert.equal(get.method, 'GET');
    assert.equal(get.body, undefined);
    assert.deepEqual({...get.headers}, {Accept: 'application/json'});
    assert.equal(post.url, base + '/control/phone/' + id + '/' + report + '/');
    assert.equal(post.method, 'POST');
    assert.equal(post.body, '');
    assert.deepEqual({...post.headers}, {
        Origin: base, Referer: get.url, Cookie: 'csrftoken=' + cookie,
        'X-CSRFToken': token, 'Content-Type': 'application/x-www-form-urlencoded', Accept: 'application/json',
    });
    for (const call of calls) {
        assert.equal(call.timeoutInterval, 5);
        assert.equal(call.onRedirect({}), null);
        assert(!call.allowInsecureRequest);
    }
    assert.equal(outputs.length, 2);
    assert.equal(outputs[0][0], manual ? 'preview' : 'shortcut');
    assert.match(outputs[0][1], report === 'test' ? /unchanged/ : changed ? /new status/ : /already/);
    assert.equal(outputs[1], 'done');
}

async function run() {
    await check({manual: true});
    await check({input: 'test'});
    await check({input: 'home', changed: true});
    await check({input: 'away', id: '9007199254740993'});
    await check({input: 'test', base: 'http://127.0.0.1:18376'});
    for (const report of ['home', 'away', 'test']) {
        await check({input: [report], texts: [], report});
        await check({input: null, texts: [report], report});
        await check({texts: [report], report});
        await check({input: report, texts: [report], report});
        await check({input: [report], texts: [report], report});
    }
    for (const input of [undefined, null, 1, '', 'HOME', [], [['home']], ['away', 'home'],
        ['away', 'away'], ['HOME'], {report: 'home'}, 'home/../', 'away?location=secret']) {
        await check({input, fail: 0});
    }
    for (const args of [
        {texts: []}, {texts: 'home'}, {texts: ['']}, {texts: ['away', 'home']},
        {input: 'away', texts: ['home']}, {input: ['home'], texts: ['home', 'away']},
        {input: 'bad', texts: ['home']}, {texts: ['home'], extension: true},
        {texts: ['away'], manual: true}, {input: 'home', extension: true},
    ]) await check({...args, fail: 0});
    for (const base of ['http://example.test.ts.net', origin + '/', origin + ':443', origin + '@host',
        'https://x.test.ts.net.evil.invalid', 'http://127.0.0.1:1000', 'http://127.0.0.1:65536']) {
        await check({input: 'test', base, fail: 0});
    }
    for (const id of ['0', '7/', '-2', '1.5']) await check({input: 'test', id, fail: 0});
    for (const method of ['GET', 'POST']) {
        for (const mutate of [
            (r) => { r.response.statusCode = 403; },
            (r) => { r.response.headers = {'content-type': 'text/html'}; },
            (r) => { r.response.url = origin + '/redirect'; },
            (r) => { r.onRedirect({}); },
            () => { throw new Error('secret ' + cookie); },
            () => 'secret',
            () => ' '.repeat(4096) + '{}',
        ]) {
            await check({input: 'home', alter: r => r.method === method ? mutate(r) : null,
                fail: method === 'GET' ? 1 : 2});
        }
    }
    for (const alter of [
        (r, data) => { data.csrfToken = 'bad'; },
        (r) => { r.response.cookies = []; },
        (r) => { r.response.cookies.push({name: 'csrftoken', value: cookie}); },
        (r) => { r.response.cookies[1].value += '; other=secret'; },
    ]) await check({input: 'away', alter, fail: 1});
    for (const update of [{ok: false}, {changed: 'false'}, {report: 'away'}, {changed: true}]) {
        await check({input: 'test', fail: 2, alter(r, data) {
            if (r.method === 'POST') Object.assign(data, update);
        }});
    }
    console.log('Scriptable phone checks passed with synthetic requests only.');
}

run().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
