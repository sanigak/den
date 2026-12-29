// DOC: den_tv_player#clock
"use strict";
const byId = id => document.getElementById(id);
const art = document.body.dataset.art;
const lineup = {meals: "Three-day meal outlook", cat: "Cat break", project: "Household projects",
                scenery: "Field trip", bulletin: "Local desk", guide: "Forest Hills", trivia: "Den trivia",
                "project-win": "Project wins", "gym-win": "Gym wins"};
const fallback = {seconds: 30, cards: [
    {kind: "cat", title: "Chelsea", detail: "Stefan van der Walt’s photo is a test image used by scikit-image.",
     photo: {url: art + "chelsea.png", alt: "Chelsea the tabby", credit: "Stefan van der Walt · CC0"}},
    {kind: "scenery", title: "Saguaro National Park", detail: "Arizona · Station break",
     photo: {url: art + "saguaro.jpg", alt: "Saguaro cacti at sunset", credit: "National Park Service",
             page: "https://commons.wikimedia.org/wiki/File:Saguaro_National_Park_at_sunset.jpg"}}
]};
let library, lastHalf, countdown;
let feed, clockText, dateText, lastFrame, progress, pending, retry, messageTimer;
let serverStamp = Date.now(), received = performance.now(), cursor = null;
let paintedStep = null, nextExpiry = Infinity, nextPoll = Infinity;

function node(tag, cls, text) {
    const item = document.createElement(tag);
    if (cls) item.className = cls;
    if (text != null) item.textContent = text;
    return item;
}

function announce(text) {
    clearTimeout(messageTimer);
    byId("message").textContent = text;
    if (text) messageTimer = setTimeout(() => { byId("message").textContent = ""; }, 4000);
}

function link(cls, label, raw, local = false) {
    if (typeof raw !== "string" || !raw || /[\x00-\x20\\]/.test(raw)) return null;
    let url;
    try { url = new URL(raw, location.origin); } catch { return null; }
    if (url.username || url.password) return null;
    if (local) {
        const allowed = ["/planner/", "/projects/"].includes(url.pathname) || /^\/projects\/[1-9]\d*\/$/.test(url.pathname);
        if (url.origin !== location.origin || !allowed) return null;
    } else if (!/^https:\/\//i.test(raw) || url.protocol !== "https:") return null;
    const a = node("a", cls, label);
    a.href = url.href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
}

function localImage(photo) {
    return typeof photo?.url === "string" && photo.url.startsWith(art) &&
        /^(?:(?:meals|venues|cats|scenery)\/)?[a-z0-9_-]+\.(?:jpe?g|png|webp)$/i.test(photo.url.slice(art.length));
}

function dateFor(iso, format) {
    return new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", {...format, timeZone: "UTC"});
}

function deskHead(card) {
    const head = node("header", "desk-head");
    const left = node("div");
    left.append(node("p", "eyebrow", card.label), node("h1", "", card.title));
    head.append(left);
    if (card.period) head.append(node("span", "window", card.period));
    return head;
}

function deskFoot(card, text) {
    const foot = node("div", "info");
    if (text) foot.append(node("span", "", text));
    const source = link("source", "Open in Den ↗", card.link, true);
    if (source) foot.append(source);
    return foot;
}

function mealImage(row, index, lap) {
    const photos = (row.photos || [row.photo]).filter(localImage);
    if (!photos.length) return null;
    const frame = node("div", "meal-image");
    function choose(attempt) {
        if (attempt >= photos.length) {
            frame.remove();
            return;
        }
        const photo = photos[(lap + index + attempt) % photos.length];
        const image = node("img");
        image.alt = photo.alt;
        image.addEventListener("error", () => choose(attempt + 1), {once: true});
        const label = "Stock · " + photo.credit;
        const credit = link("meal-credit", label, photo.page) || node("span", "meal-credit", label);
        frame.replaceChildren(image, credit);
        image.src = photo.url;
    }
    choose(0);
    return frame;
}

function forecast(card, lap) {
    const body = node("section", "desk-board");
    const grid = node("div", "forecast");
    for (const [i, row] of card.rows.entries()) {
        const col = node("section", "forecast-day");
        const header = node("header");
        const day = ["Today", "Tomorrow", dateFor(row.date, {weekday: "long"})][i];
        const date = dateFor(row.date, {month: "short", day: "numeric", weekday: i < 2 ? "short" : undefined});
        header.append(node("b", "day-label", day), node("span", "date-tag", date));
        col.append(header, node("h2", "dish", row.name));
        const frame = mealImage(row, i, lap);
        if (frame) col.append(frame);
        if (row.ingredients?.length) {
            const ingredients = node("ul", "ingredients");
            ingredients.setAttribute("aria-label", "Ingredients");
            for (const entry of row.ingredients) ingredients.append(node("li", "", entry));
            col.append(ingredients);
        }
        if (row.prep?.length) {
            const n = lap % row.prep.length;
            const cue = node("div", "prep");
            cue.append(node("b", "", row.prep.length > 1 ? "Prep " + (n + 1) + " / " + row.prep.length : "Prep"),
                       node("span", "", row.prep[n]));
            col.append(cue);
        }
        grid.append(col);
    }
    const count = card.groceries;
    body.append(deskHead(card), grid, deskFoot(card, count == null ? "" : count + (count === 1 ? " shopping-list item" : " shopping-list items")));
    return body;
}

function projectDate(iso) {
    const year = iso.slice(0, 4) === feed.date.slice(0, 4) ? undefined : "numeric";
    return dateFor(iso, {month: "short", day: "numeric", year});
}

function docket(card) {
    const body = node("section", "desk-board");
    const list = node("ol", "agenda");
    for (const row of card.rows) {
        const item = node("li", "agenda-item");
        const date = node("div", "project-date");
        if (row.status === "Overdue") date.classList.add("late");
        date.append(node("span", "", row.status === "Past start" ? "Start was" : row.status));
        if (row.date) date.append(node("strong", "", projectDate(row.date)));
        const copy = node("div", "project-copy");
        const title = link("task-name", row.name, row.link, true) || node("span", "task-name", row.name);
        const details = [];
        if (row.category && row.category !== "Other") details.push(row.category);
        details.push(row.assignees?.length ? row.assignees.join(", ") : "Unassigned");
        if (row.days) details.push(row.days + (row.days === 1 ? " day" : " days"));
        if (row.status === "Starts" && row.due) details.push("Due " + projectDate(row.due));
        if (row.urgency > 2) item.classList.add("priority");
        const meta = node("p", "project-meta");
        if (row.priority) meta.append(node("b", "", row.priority + " priority"));
        meta.append(node("span", "", details.join(" · ")));
        copy.append(title, meta);
        item.append(date, copy);
        list.append(item);
    }
    if (!card.rows.length) list.append(node("li", "agenda-empty", card.empty));
    const summary = card.count ? card.count + (card.count === 1 ? " open project" : " open projects") : "";
    body.append(deskHead(card), list, deskFoot(card, summary));
    return body;
}

function photograph(photo, slide) {
    if (!localImage(photo)) {
        slide.classList.add("no-photo");
        return;
    }
    const img = node("img", "shot");
    img.alt = photo.alt || "";
    const credit = link("photo-credit", photo.credit, photo.page) || node("span", "photo-credit", photo.credit);
    img.addEventListener("error", () => {
        img.remove();
        credit.remove();
        slide.classList.add("no-photo");
    }, {once: true});
    img.src = photo.url;
    slide.append(img, credit);
}

function report(card, slide) {
    if (["health-ai", "marketing", "deal", "place"].includes(card.desk)) slide.classList.add("desk-" + card.desk);
    photograph(card.photo, slide);
    const deck = node("section", "story-deck");
    const copy = node("div", "story-copy");
    const slug = [card.label, card.area].filter(Boolean).join(" / ");
    const title = node("div", "headline");
    title.append(node("h1", "", card.title), node("p", "", card.detail));
    const notice = node("div", "notice", card.notice);
    copy.append(node("span", "slug", slug), title, notice);
    deck.append(copy);
    const source = link("qr-box", "", card.link);
    if (source) {
        if (typeof card.qr === "string" && card.qr.length < 100000 && /^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/]+=*$/.test(card.qr)) {
            const img = node("img");
            img.src = card.qr;
            img.alt = "Scan for " + card.source;
            source.append(img);
        }
        source.append(node("span", "qr-label", (card.source || "Source") + " ↗"));
        deck.append(source);
    } else if (card.source) notice.append(node("span", "", " · " + card.source));
    slide.append(deck);
}

// DOC: den_tv_player#rotation
const seeds = {scenery: 131, cat: 157, trivia: 197, guide: 251};
const orders = new Map();

function order(kind, cycle, size) {
    let seed = (cycle * 65537 + seeds[kind]) >>> 0;
    const indices = Array.from({length: size}, (_, i) => i);
    for (let i = size - 1; i > 0; i--) {
        seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
        const j = Math.floor((seed / 4294967296) * (i + 1));
        [indices[i], indices[j]] = [indices[j], indices[i]];
    }
    return indices;
}

function pick(kind, turn) {
    const deck = library[kind], size = deck.length;
    const cycle = Math.floor(turn / size);
    let pack = orders.get(kind);
    if (pack?.cycle !== cycle) {
        const indices = order(kind, cycle, size);
        const prior = order(kind, cycle - 1, size);
        if (indices[0] === prior[size - 1]) [indices[0], indices[1]] = [indices[1], indices[0]];
        pack = {cycle, indices};
        orders.set(kind, pack);
    }
    return {...deck[pack.indices[turn % size]], kind};
}

function stationBreak(card, slide) {
    photograph(card.photo, slide);
    const band = node("section", "break-deck");
    band.append(node("span", "slug", card.kind === "cat" ? "Cat break" : "Field trip"),
                node("h1", "", card.title));
    if (card.detail) band.append(node("p", "", card.detail));
    if (card.source) {
        const source = link("fact-source", "Read more ↗", card.source);
        if (source) band.append(source);
    }
    slide.append(band);
}

function trivia(card, slide, reveal) {
    const board = node("section", "quiz-board");
    const heading = node("div", "quiz-heading");
    heading.append(node("strong", "quiz-brand", "Den trivia"), node("span", "topic", card.category));
    const content = node("div", "quiz-copy");
    const meter = node("div", "quiz-meter");
    if (reveal) {
        slide.classList.add("reveal");
        content.append(node("p", "recap", card.question), node("h1", "", card.answer), node("p", "explanation", card.detail));
        meter.append(node("b", "", "Answer"));
        const source = link("source", "Read more ↗", card.source);
        if (source) meter.append(source);
    } else {
        content.append(node("h1", "", card.question));
        meter.append(node("span", "", "Answer in"), node("b", "countdown"));
    }
    board.append(heading, content, meter);
    slide.append(board);
}

// DOC: den_tv_player#wins
function winBoard(card, turn, count) {
    const project = card.kind === "project-win";
    const body = node("section", "win-board");
    const header = node("div", "win-header");
    header.append(node("b", "win-brand", card.label), node("span", "win-rule"),
                  node("span", "", dateFor(card.date, {weekday: "long", month: "short", day: "numeric"})));
    const copy = node("div", "win-copy");
    const bottom = node("div", "win-bottom");
    const art = byId(project ? "project-art" : "gym-art").content.cloneNode(true);
    const title = node("h1", card.title.length > 42 ? "long-title" : "", card.title);
    if (project) {
        const who = card.closed_by ? "Closed by " + card.closed_by : "Completed";
        copy.append(node("b", "win-kicker", [who, card.category === "Other" ? "" : card.category].filter(Boolean).join(" · ")), title);
        if (card.detail) copy.append(node("p", "win-detail", card.detail));
        if (card.assigned) copy.append(node("p", "win-detail", "Assigned to " + card.assigned));
        const notes = card.comments;
        if (notes.length) {
            const note = notes[((turn % notes.length) + notes.length) % notes.length];
            const quote = node("blockquote", "win-quote");
            quote.append(node("p", "", "“" + note.text + "”"), node("cite", "", note.author));
            copy.append(quote);
        }
        bottom.append(node("span", "", count + (count === 1 ? " project" : " projects") + " finished this week"));
        const more = card.comment_count ? card.comment_count + (card.comment_count === 1 ? " comment" : " comments") : "Open project";
        const source = card.link && link("win-link", more + " ↗", card.link, true);
        if (source) bottom.append(source);
    } else {
        const badges = {strength: "New estimated 1-rep max", reps: "New rep record",
                        early: "Before 7 AM", late: "After hours", streak: "Attendance", attendance: "Gym attendance"};
        const metric = node("div", "win-metric");
        metric.append(node("strong", "", card.metric), node("span", "", card.unit));
        copy.append(node("b", "win-kicker", card.athlete + " · " + badges[card.award]), title,
                    metric, node("p", "win-detail", card.detail));
        bottom.append(node("span", "", "Den Fitness"), node("span", "", count === 1 ? "1 win" : count + " recent wins"));
    }
    body.append(header, copy, art, bottom);
    return body;
}
function onAir(base, turn, now) {
    const choices = (base.options || []).filter(item => {
        if (!item.expires_at) return true;
        const expires = Date.parse(item.expires_at);
        if (!(expires > now)) return false;
        nextExpiry = Math.min(nextExpiry, expires);
        return true;
    });
    if (base.kind === "guide") {
        const current = choices.length && turn % 2;
        const item = current ? choices[Math.floor(turn / 2) % choices.length] :
            pick("guide", choices.length ? Math.floor(turn / 2) : turn);
        return {...item, kind: "guide", label: "Forest Hills", area: item.category || "Coming up"};
    }
    if (base.kind === "bulletin") {
        if (choices.length > base.offset) return choices[(turn * base.stride + base.offset) % choices.length];
        const jump = base.slot === "discovery" ? 1 : 2;
        return pick("scenery", turn + Math.floor(jump * library.scenery.length / 3));
    }
    if (base.wins?.length && (base.kind === "cat" || base.kind === "scenery")) {
        const pass = Math.floor(turn / 2);
        if (turn % 2 === (base.kind === "cat" ? 1 : 0)) {
            const size = base.wins.length;
            return {...base.wins[pass % size], turn: Math.floor(pass / size), count: size};
        }
        return pick(base.kind, pass);
    }
    if (base.kind in seeds && library) return pick(base.kind, turn);
    return base;
}

function show(step, now, secondHalf) {
    nextExpiry = Infinity;
    const count = feed.cards.length;
    const current = step % count;
    const lap = Math.floor(step / count);
    const card = onAir(feed.cards[current], lap, now);
    const next = onAir(feed.cards[(step + 1) % count], Math.floor((step + 1) / count), now);
    const reveal = card.kind === "trivia" && secondHalf;
    const frame = JSON.stringify([step, count, card, next.label, next.kind, reveal]);
    if (frame !== lastFrame) {
        const slide = node("article", "kind-" + card.kind + (paintedStep !== step ? " arrive" : ""));
        slide.id = "slide";
        if (card.kind === "meals") slide.append(forecast(card, lap));
        else if (card.kind === "project") slide.append(docket(card));
        else if (card.kind === "project-win" || card.kind === "gym-win") {
            slide.append(winBoard(card, card.turn, card.count));
        }
        else if (card.kind === "bulletin" || card.kind === "guide") report(card, slide);
        else if (card.kind === "trivia") trivia(card, slide, reveal);
        else stationBreak(card, slide);
        countdown = slide.querySelector(".countdown");
        byId("stage").replaceChildren(slide);
        byId("stage").scrollTop = 0;
        byId("next-title").textContent = next.kind === "bulletin" ? next.label : lineup[next.kind];
        progress = node("progress");
        progress.max = 1;
        const segments = feed.cards.map((_, index) => index === current ? progress : node("i"));
        byId("segments").replaceChildren(...segments);
        byId("segments").setAttribute("aria-label", "Slide " + (current + 1) + " of " + count);
        lastFrame = frame;
    }
    paintedStep = step;
}

function serverNow() {
    return serverStamp + performance.now() - received;
}

function position() {
    if (!cursor) return serverNow();
    return cursor.position + (cursor.paused ? 0 : performance.now() - cursor.at);
}

function tick(force = false) {
    if (!feed || document.hidden) return;
    const now = serverNow();
    const slot = position() / (feed.seconds * 1000);
    const step = Math.floor(slot);
    const fraction = slot - step;
    const secondHalf = fraction >= 0.5;
    if (force || paintedStep !== step || now >= nextExpiry || lastHalf !== secondHalf) show(step, now, secondHalf);
    lastHalf = secondHalf;
    if (countdown) {
        const seconds = Math.ceil((0.5 - fraction) * feed.seconds) + "s";
        if (countdown.textContent !== seconds) countdown.textContent = seconds;
    }
    progress.value = fraction;
    if (now >= nextPoll && !pending) refresh();
}

function controls() {
    const live = byId("live"), pause = byId("pause");
    const offline = feed === fallback;
    live.textContent = offline ? "Retry" : cursor ? "Go live" : "Live";
    live.setAttribute("aria-pressed", String(!cursor && !offline));
    live.title = (offline ? "Retry connection" : "Return to the household program") + " (L)";
    pause.classList.toggle("paused", !!cursor?.paused);
    pause.setAttribute("aria-label", cursor?.paused ? "Play slideshow" : "Pause slideshow");
    pause.title = pause.getAttribute("aria-label") + " (Space)";
    for (const button of document.querySelectorAll(".transport button")) button.disabled = false;
    tick(true);
}

function move(steps) {
    if (!feed) return;
    announce("");
    const duration = feed.seconds * 1000;
    const step = Math.floor(position() / duration) + steps;
    cursor = {position: Math.max(0, step) * duration, at: performance.now(), paused: !!cursor?.paused};
    controls();
}

function togglePause() {
    if (!feed) return;
    cursor = {position: position(), at: performance.now(), paused: !cursor?.paused};
    controls();
    announce(cursor.paused ? "Paused on this screen" : "Playing on this screen · Go live to rejoin");
}

function goLive() {
    if (!feed) return;
    announce("");
    cursor = null;
    controls();
    refresh();
}

function clock() {
    const now = serverNow();
    byId("today").textContent = dateText.format(now);
    byId("clock").textContent = clockText.format(now);
}

function setZone(zone) {
    dateText = new Intl.DateTimeFormat("en-US", {timeZone: zone, weekday: "short", month: "short", day: "numeric"});
    clockText = new Intl.DateTimeFormat("en-US", {timeZone: zone, hour: "numeric", minute: "2-digit"});
    clock();
}

function install(next, elapsed) {
    if (!Number.isFinite(next.server_time) || next.server_time <= 0 || !Number.isFinite(next.seconds) ||
        !Number.isFinite(new Date(next.server_time * 1000 + 500).getTime()) ||
        next.seconds < 1 || !Array.isArray(next.cards) || !next.cards.length ||
        next.cards.some(card => !Object.keys(lineup).includes(card.kind))) throw new Error();
    const previous = feed;
    if (cursor && previous !== fallback) {
        const slot = position() / (previous.seconds * 1000);
        const old = previous.cards[Math.floor(slot) % previous.cards.length];
        const replacement = next.cards.findIndex(c => (c.slot || c.kind) === (old.slot || old.kind));
        const step = Math.floor(slot / previous.cards.length) * next.cards.length + Math.max(0, replacement);
        cursor.position = (step + slot % 1) * next.seconds * 1000;
        cursor.at = performance.now();
    } else cursor = null;
    feed = next;
    received = performance.now();
    serverStamp = next.server_time * 1000 + Math.min(500, elapsed / 2);
    setZone(next.zone);
    const duration = next.seconds * 1000;
    nextPoll = (Math.floor(serverStamp / duration) + 1) * duration + 300;
    const warnings = next.warnings || [];
    byId("status").textContent = warnings.length ? warnings.join(" · ") : next.mode;
    byId("status").classList.toggle("warn", warnings.length > 0);
    controls();
}

function offAir() {
    clearTimeout(retry);
    announce("");
    nextPoll = Infinity;
    if (feed !== fallback) cursor = null;
    feed = fallback;
    byId("status").textContent = "Offline · retrying";
    byId("status").classList.add("warn");
    controls();
    if (!document.hidden) retry = setTimeout(refresh, 10000);
}

async function refresh() {
    if (pending || document.hidden) return;
    clearTimeout(retry);
    const controller = new AbortController();
    pending = controller;
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
        const options = {mode: "same-origin", credentials: "same-origin", cache: "no-store",
                         redirect: "error", signal: controller.signal};
        if (!library) {
            const response = await fetch(document.body.dataset.library, options);
            if (!response.ok) throw new Error();
            const decks = await response.json();
            if (Object.keys(seeds).some(key => !Array.isArray(decks[key]) || decks[key].length < 3)) throw new Error();
            if (pending !== controller) return;
            library = decks;
        }
        const start = performance.now();
        const result = await fetch(document.body.dataset.program + "?v=2", options);
        if (!result.ok) throw new Error();
        const next = await result.json();
        if (pending === controller) install(next, performance.now() - start);
    } catch {
        if (pending === controller) offAir();
    } finally {
        clearTimeout(timeout);
        if (pending === controller) pending = null;
    }
}

function stop() {
    clearTimeout(retry);
    pending?.abort();
    pending = null;
}

function fullButton() {
    const button = byId("full");
    const theater = document.body.classList.contains("theater");
    const label = theater ? "Exit theater view" : document.fullscreenElement ? "Exit full screen" : "Enter full screen";
    button.classList.toggle("expanded", !!document.fullscreenElement || theater);
    button.setAttribute("aria-label", label);
    button.title = label + " (F)";
}

async function full() {
    if (document.body.classList.contains("theater")) document.body.classList.remove("theater");
    else if (document.fullscreenElement) await document.exitFullscreen().catch(() => {});
    else {
        try {
            await document.documentElement.requestFullscreen();
        } catch {
            document.body.classList.add("theater");
            announce("Full screen unavailable · Using theater view");
        }
    }
    fullButton();
}

byId("prev").addEventListener("click", () => move(-1));
byId("next").addEventListener("click", () => move(1));
byId("pause").addEventListener("click", togglePause);
byId("live").addEventListener("click", goLive);
byId("full").addEventListener("click", full);
document.addEventListener("fullscreenchange", fullButton);
document.addEventListener("keydown", event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.repeat) return;
    if (event.code === "Space" && !event.target.closest("button,a")) { event.preventDefault(); togglePause(); }
    if (event.key === "ArrowRight") move(1);
    if (event.key === "ArrowLeft") move(-1);
    if (event.key.toLowerCase() === "l") goLive();
    if (event.key.toLowerCase() === "f" || (event.key === "Escape" && document.body.classList.contains("theater"))) full();
});
document.addEventListener("visibilitychange", () => document.hidden ? stop() : refresh());
window.addEventListener("pagehide", stop);
window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
window.addEventListener("offline", () => { stop(); offAir(); });
window.addEventListener("online", refresh);
setZone("UTC");
refresh();
setInterval(tick, 150);
setInterval(clock, 1000);
