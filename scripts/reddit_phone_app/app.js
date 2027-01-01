'use strict';
// One reply at a time. Everything Ben does is kept on the phone first and sent to the Mac after, so a dead
// connection, a double tap or iOS closing the app never loses an edit or an answer.
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) if (k.includes('-') || k === 'role') n.setAttribute(k, v); else n[k] = v;
  n.append(...kids.filter(k => k != null && k !== false));
  return n;
};
const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };

let data = read('data', null);      // the last list from the Mac
let ops = read('ops', []);          // answers and edits not yet on the Mac
let away = read('away', {});        // id -> when its text was copied and Reddit opened
let here = (location.pathname.match(/^\/i\/([a-z0-9-]+)$/) || [])[1] || null;
let editing = false, offline = false, file = null, fileFor = null, lockedUntil = 0, push = null, why = '', asked = false, noteText = '';

const merged = () => (data?.items || []).map(i => ops.reduce((a, o) => o.id === i.id ? {...a, ...o.set} : a, i));
const waiting = () => merged().filter(i => i.state === 'waiting')
  .sort((a, b) => (!!away[b.id] - !!away[a.id]) || (b.best - a.best) || ((b.kind === 'post') - (a.kind === 'post')));
const ago = t => { const m = Math.round((Date.now() - t) / 6e4);
  return m < 2 ? 'just now' : m < 60 ? `${m} minutes ago` : m < 120 ? 'an hour ago' : m < 1440 ? `${Math.floor(m / 60)} hours ago` : 'over a day ago'; };

// ---- sending

let sending = false;
async function flush() {
  if (sending) return;
  sending = true;
  try {
    while (ops.length) {
      const o = ops[0];
      const r = await fetch('/i/' + o.id, {method: 'POST', body: new URLSearchParams(o.set), signal: AbortSignal.timeout(8000)});
      if (r.status >= 500) throw 0;
      if (r.ok) data.items = data.items.map(i => i.id === o.id ? {...i, ...o.set} : i);
      ops = ops.filter(x => x !== o);
      keep('ops', ops); keep('data', data);
    }
  } finally { sending = false; }
}
function change(id, set) {
  // Only the newest edit of a text is worth sending.
  ops = ops.filter((o, n) => !(set.body != null && o.id === id && o.set.body != null && !(sending && n === 0)));
  ops.push({id, set});
  keep('ops', ops);
}
async function sync() {
  try {
    await flush();
    const r = await fetch('/data', {signal: AbortSignal.timeout(8000)});
    if (!r.ok) throw 0;
    data = await r.json();
    keep('data', data);
    offline = false;
    const known = new Set(data.items.map(i => i.id));
    away = Object.fromEntries(Object.entries(away).filter(([id]) => known.has(id)));
    keep('away', away);
  } catch { offline = true; }
  if (!editing) render();
  setUpPush();
}

// ---- actions

const setAway = (id, on) => { if (on) away[id] = Date.now(); else delete away[id]; keep('away', away); };
const copy = text => navigator.clipboard.writeText(text).then(() => true, () => false);
const spare = () => Date.now() < lockedUntil;  // a second tap must not land on the next card

function leave(it, text) {
  // Runs inside the tap: the copy starts first, then the link's own default opens Reddit.
  return e => {
    if (spare()) return e.preventDefault();
    lockedUntil = Date.now() + 1200;
    const done = copy(text());
    stopEdit();
    setAway(it.id, true);
    noteText = '';
    // The link must still be in the page when the browser follows it.
    setTimeout(async () => { if (!await done) noteText = 'The copy did not work. Tap Copy only before you paste.'; render(); }, 60);
    flush().catch(() => {});
  };
}
function answer(it, state) {
  if (spare()) return;
  lockedUntil = Date.now() + 450;
  const url = $('posted-url')?.value.trim();
  const was = away[it.id];
  stopEdit();
  setAway(it.id, false);
  change(it.id, url && state === 'posted' ? {state, link: url} : {state});
  noteText = '';
  here = null;
  render(true);
  toast(state === 'waiting' ? 'Back in the list' : `Previous one marked ${state}`, () => {
    change(it.id, {state: it.state});
    if (was) { away[it.id] = was; keep('away', away); }
    here = it.id;
    render(true);
    flush().catch(() => {});
  });
  flush().catch(() => { offline = true; render(); });
}
let toastTimer;
function toast(text, undo) {
  clearTimeout(toastTimer);
  const t = $('toast');
  t.replaceChildren(el('span', {textContent: text}), el('button', {textContent: 'Undo', onclick: () => { t.hidden = true; undo(); }}));
  t.hidden = false;
  toastTimer = setTimeout(() => { t.hidden = true; measure(); }, 5000);
  measure();
}
function stopEdit() {
  const t = $('edit');
  if (!editing || !t) return;
  editing = false;
  const it = merged().find(i => i.id === here);
  if (it && t.value.trim() && t.value !== it.body) change(it.id, {body: t.value});
}
const textNow = it => () => ($('edit')?.value.trim() ? $('edit').value : merged().find(i => i.id === it.id).body);

// ---- the screen

function render(moved) {
  if (!data) {
    $('card').replaceChildren(el('div', {className: 'done-page'}, el('h1', {textContent: offline ? 'No saved replies' : 'Opening'}),
      offline && el('p', {className: 'note', textContent: 'Your Mac did not answer. Check that Tailscale is on.'})));
    $('progress').hidden = true;
    return notice();
  }
  const all = merged(), left = waiting();
  const it = all.find(i => i.id === here) || left[0];
  here = it?.id || null;
  if (location.pathname !== '/') history.replaceState(null, '', '/');
  navigator.setAppBadge?.(left.length).catch(() => {});

  const today = all.filter(i => i.state !== 'waiting');
  $('progress').hidden = !all.length;
  $('ticks').replaceChildren(...today.map(() => el('i', {className: 'done'})), ...left.map(i => el('i', {className: i.id === here ? 'here' : ''})));
  $('progress').classList.toggle('all', !left.length);
  $('count').textContent = left.length ? `${left.length} left` : 'All items';
  $('progress').setAttribute('aria-label', `${left.length} left. Show all`);
  notice();
  document.body.classList.toggle('editing', editing && !!it);
  if (!it) { finished(all); } else { $('card').replaceChildren(...card(it)); bar(it); }
  if (moved) {
    scrollTo(0, 0);
    $('card').classList.remove('in'); void $('card').offsetWidth; $('card').classList.add('in');
    $('card').querySelector('h1')?.focus({preventScroll: true});
  }
  measure();
}
function notice() {
  const n = $('notice');
  const text = offline && data ? 'Your Mac did not answer. Showing saved replies. Check that Tailscale is on.' : noteText;
  n.hidden = !(text || (offline && !data));
  n.replaceChildren(text);
  if (offline) n.append(el('button', {textContent: 'Try again', onclick: () => sync()}));
}
function finished(all) {
  const posted = all.filter(i => i.state === 'posted'), skipped = all.filter(i => i.state === 'skipped').length, fresh = all.some(i => i.added.slice(0, 10) === data.today);
  $('card').replaceChildren(el('div', {className: 'done-page'},
    el('h1', {tabIndex: -1, textContent: fresh ? 'All done for today' : 'Nothing new yet today'}),
    el('p', {className: 'note', textContent: all.length ? `${posted.length} posted` + (skipped ? `, ${skipped} skipped` : '') : 'New replies arrive in the morning.'}),
    el('ul', {}, ...posted.map(row), ...all.filter(i => i.state === 'skipped').map(row))));
  $('bar').replaceChildren();
}
function card(it) {
  const post = it.kind === 'post';
  const thread = el('section', {className: 'thread'},
    el('p', {className: 'sub'}, el('b', {textContent: 'r/' + it.sub}), it.product && el('span', {textContent: it.product}),
      post && it.flair && el('span', {textContent: 'Flair: ' + it.flair})),
    el('h1', {tabIndex: -1, textContent: it.title}),
    el('p', {className: 'note'}, it.best && el('span', {className: 'pick', textContent: 'Best one today. '}), it.note));
  const page = el('section', {className: 'page'});
  if (post && it.video) page.append(el('div', {className: 'head', textContent: 'Video'}),
    el('video', {src: '/v/' + it.id, controls: true, playsInline: true, preload: 'metadata'}));
  const head = el('div', {className: 'head'}, el('h2', {textContent: post ? 'Body' : 'Your reply'}));
  head.firstChild.className = 'note';
  page.append(head);
  if (editing) {
    const t = el('textarea', {id: 'edit', value: it.body, 'aria-label': post ? 'Body' : 'Your reply', autocapitalize: 'sentences'});
    const size = () => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px'; };
    const first = it.original || it.body;
    const back = el('button', {textContent: 'Restore', 'aria-label': 'Restore the original text', hidden: it.body === first,
      onclick: () => { t.value = first; t.dispatchEvent(new Event('input')); t.focus(); }});
    t.addEventListener('input', () => { size(); back.hidden = t.value === first; if (t.value.trim()) change(it.id, {body: t.value}); });
    // The keyboard covers the thumb bar, so its button moves up here.
    head.replaceChildren(el('button', {textContent: 'Done', onclick: () => { stopEdit(); render(); flush().catch(() => {}); }}), back, it.video ? '' : goLink(it));
    page.append(t);
    requestAnimationFrame(size);
  } else {
    const tools = el('span');
    if (it.original && it.original !== it.body && it.state === 'waiting' && !away[it.id])
      tools.append(el('button', {textContent: 'Restore', 'aria-label': 'Restore the original text', onclick: () => {
        const mine = it.body;
        change(it.id, {body: it.original}); render(); flush().catch(() => {});
        toast('Original text is back', () => { change(it.id, {body: mine}); render(); flush().catch(() => {}); });
      }}));
    // What was copied is what gets recorded: no edits between the copy and the answer.
    if (it.state === 'waiting' && !away[it.id]) tools.append(el('button', {textContent: 'Edit', onclick: () => {
      $('toast').hidden = true; noteText = ''; editing = true; render(); $('edit').focus({preventScroll: true}); scrollTo(0, 0); }}));
    head.append(tools);
    page.append(el('p', {className: 'text', textContent: it.body}));
  }
  if (post && away[it.id]) page.append(el('label', {className: 'link', textContent: 'Link to your post (optional)'},
    el('input', {id: 'posted-url', inputMode: 'url', autocomplete: 'off', value: it.link || ''})));
  return [thread, page];
}
function goLink(it) {
  const post = it.kind === 'post';
  return el('a', {className: 'act go', href: it.url, target: '_blank', rel: 'noreferrer', textContent: post ? 'Copy title and open' : 'Copy and open',
    onclick: leave(it, post ? () => it.title : textNow(it))});
}
function bar(it) {
  if (editing) return $('bar').replaceChildren();
  const post = it.kind === 'post', kids = [];
  const btn = (text, cls, onclick) => el('button', {className: 'act ' + cls, textContent: text, onclick});
  const again = (text, what) => { const b = el('button', {textContent: text, onclick: async () => {
    b.textContent = await copy(what()) ? 'Copied' : 'Did not copy'; setTimeout(() => { b.textContent = text; }, 1600); }}); return b; };
  if (it.state !== 'waiting') {
    kids.push(el('div', {className: 'quiet'}, el('p', {textContent: `Marked ${it.state}`}), again('Copy text', () => it.body)),
      el('div', {className: 'row'}, btn('Put back', '', () => { answer(it, 'waiting'); here = it.id; render(true); }),
        btn(waiting().length ? 'Next' : 'Close', 'go', () => { here = null; render(true); })));
  } else if (away[it.id]) {
    const old = Date.now() - away[it.id] > 6e5;
    kids.push(el('div', {className: 'quiet'}, el('p', {textContent: old ? `Copied ${ago(away[it.id])}. Posted?` : 'Posted?'}),
      again(post ? 'Copy title' : 'Copy only', post ? () => it.title : textNow(it)),
      el('a', {href: post ? it.url : it.shortcut, textContent: post ? 'Open again' : 'Reopen Reddit'})));
    kids.push(el('div', {className: 'row'}, btn('Not yet', '', () => { if (spare()) return; stopEdit(); setAway(it.id, false); noteText = ''; render(); }),
      btn(waiting().length > 1 ? 'Posted, next' : 'Posted', post ? 'wide' : 'go', () => answer(it, 'posted'))));
    if (post) kids.splice(1, 0, el('div', {className: 'row'}, again('Copy body', textNow(it))));
    if (post) { kids[1].firstChild.className = 'act go'; kids[1].classList.add('step'); }
  } else {
    const go = post && it.video && navigator.canShare ? share(it)
      : goLink(it);
    kids.push(el('div', {className: 'row'}, btn('Skip', '', () => answer(it, 'skipped')), go));
  }
  $('bar').replaceChildren(...kids);
}
function share(it) {
  // The file has to be here before the tap, or iOS refuses the share sheet.
  const b = el('button', {className: 'act go', textContent: 'Copy title and share video'});
  const ready = fileFor === it.id && file;
  if (!ready) {
    b.textContent = 'Getting the video'; b.setAttribute('aria-disabled', 'true');
    fetch('/v/' + it.id).then(r => r.ok ? r.blob() : Promise.reject()).then(x => {
      file = new File([x], 'video.mp4', {type: 'video/mp4'}); fileFor = it.id; if (here === it.id && !editing) render();
    }).catch(() => { b.removeAttribute('aria-disabled'); b.textContent = 'Try the video again'; b.onclick = () => bar(it); });
    return b;
  }
  b.onclick = () => {
    if (spare()) return;
    lockedUntil = Date.now() + 1200;
    copy(it.title);
    setAway(it.id, true);
    if (navigator.canShare({files: [file]})) navigator.share({files: [file]}).catch(() => {});
    else { const a = el('a', {href: URL.createObjectURL(file), download: 'video.mp4'}); a.click(); }
    render();
  };
  return b;
}

// ---- all items

function row(i) {
  const word = i.state === 'waiting' ? (away[i.id] ? 'Posted?' : i.best ? 'Best one today' : 'Waiting') : i.state[0].toUpperCase() + i.state.slice(1);
  const li = el('li', {}, el('button', {onclick: () => { stopEdit(); here = i.id; $('sheet').close(); render(true); }},
    el('small', {}, el('span', {textContent: (i.kind === 'post' ? 'Post in ' : 'Reply in ') + `r/${i.sub}` + (i.product ? `, ${i.product}` : '')}), el('span', {textContent: word})),
    el('span', {className: 't', textContent: i.title})));
  if (i.id === here) li.setAttribute('aria-current', 'true');
  return li;
}
$('progress').onclick = () => {
  const s = $('sheet'), done = merged().filter(i => i.state !== 'waiting');
  s.replaceChildren(el('div', {className: 'head'}, el('h1', {id: 'sheet-title', tabIndex: -1, autofocus: true, textContent: 'All items'}),
    el('button', {textContent: 'Close', onclick: () => s.close()})), el('ul', {}, ...waiting().map(row), ...done.map(row)),
    el('div', {className: 'setup', id: 'setup'}));
  s.showModal();
  showPush();
};
$('sheet').addEventListener('click', e => { if (e.target === $('sheet')) $('sheet').close(); });

// ---- notifications

const bytes = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
async function enrol(sub) {
  const j = sub.toJSON();
  const r = await fetch('/push', {method: 'POST', body: new URLSearchParams({endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth})});
  if (!r.ok) throw `the Mac said ${r.status}`;
}
async function setUpPush() {
  if (push === 'on' || offline || !('serviceWorker' in navigator)) return;
  try {
    const reg = await navigator.serviceWorker.register('/sw.js');
    if (!('pushManager' in reg)) push = 'install';
    else if (Notification.permission === 'denied') push = 'denied';
    else {
      const sub = await reg.pushManager.getSubscription();
      if (sub && Notification.permission === 'granted') { await enrol(sub); push = 'on'; } else push = 'off';
    }
  } catch (e) { push = 'error'; why = e?.name || String(e); }
  showPush();
}
async function turnOn() {
  asked = true;
  try {
    if (await Notification.requestPermission() !== 'granted') { push = 'denied'; return showPush(); }
    const reg = await navigator.serviceWorker.ready;
    await enrol(await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: bytes(data.key)}));
    push = 'on';
  } catch (e) { push = 'error'; why = e?.name || String(e); }
  showPush();
}
function showPush() {
  const words = {install: 'For notifications: tap Share, Add to Home Screen, then open Reddit from your Home Screen.',
    denied: 'Notifications are blocked. Turn them on in Settings, Notifications, Reddit.', on: 'Notifications are on.',
    error: `Notifications could not be set up (${why}).`, off: 'Notifications are off.'}[push] || '';
  const fill = box => {
    box.replaceChildren(el('p', {textContent: words}));
    if (push === 'off' || push === 'error') box.append(el('button', {textContent: push === 'error' ? 'Try again' : 'Turn on', onclick: turnOn}));
    if (push === 'on') { const b = el('button', {textContent: 'Send a test', onclick: async () => {
      const r = await fetch('/push/test', {method: 'POST'}).catch(() => null); b.textContent = r?.ok ? 'Sent' : 'It did not go out'; }}); box.append(b); }
  };
  if ($('setup')) fill($('setup'));
  // Until they are turned on, one line under the thread offers it. A setup that fails says so in the same place.
  document.querySelector('.offer')?.remove();
  const at = document.querySelector('.thread, .done-page');
  if (at && (['install', 'off', 'error'].includes(push) || (asked && push === 'denied') || (push !== 'on' && push && at.matches('.done-page')))) { const o = el('div', {className: 'setup offer'}); fill(o); at.append(o); }
}

// ---- room for the bar

function measure() { document.documentElement.style.setProperty('--bar', $('dock').offsetHeight + 'px'); showPush(); }
addEventListener('resize', () => measure());
addEventListener('online', () => sync());
document.addEventListener('visibilitychange', () => {
  if (document.hidden) flush().catch(() => {}); else { if (!editing) render(); sync(); }
});

render();
sync();
