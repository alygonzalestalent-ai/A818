const $ = (s, el = document) => el.querySelector(s);
const main = $('#main');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const fmt = s => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, '0'); return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}`; };
const day = iso => new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
const COLORS = { talk: 'var(--talk)', hands: 'var(--hands)' };
const TITLES = { today: 'Today', find: 'Find footage', edit: 'Edit Room', calendar: 'Calendar', shorts: 'Shorts & Reels', library: 'Library', covers: 'Covers', stats: 'Stats', rules: 'Sorting rules', settings: 'Settings' };

let S = null, page = '', drawn = '', found = null, findForm = { source: '', keyword: '', from: '', to: '', title: '', steps: '' };

async function post(path, body) {
  const r = await fetch('/api/' + path, { method: 'POST', body: JSON.stringify(body || {}) });
  const j = await r.json();
  if (j.error) { alert(j.error); throw new Error(j.error); }
  await refresh(true);
  return j;
}
const media = p => '/media/' + p.slice(S.settings.library.length + 1).split(/[\\/]/).map(encodeURIComponent).join('/');
const cur = () => S.projects[S.current];

function go(p) {
  page = p; drawn = '';
  history.replaceState(null, '', `/${p}.html`);
  document.title = `${TITLES[p]} · Daily Drop`;
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('on', a.dataset.p === p));
  render();
}
document.querySelectorAll('nav a').forEach(a => a.onclick = () => go(a.dataset.p));

async function refresh(force) {
  S = await (await fetch('/api/state')).json();
  if (force) drawn = '';
  render();
}

// Pages are redrawn only when what they show has changed, so typing and the video player aren't interrupted.
function render() {
  if (!S || !page) return;
  const p = cur();
  if (page === 'edit' && p) {
    const key = JSON.stringify([p.id, p.outputs, p.pieces.map(x => x.keep), p.steps, p.notes, p.products, p.captions.length, p.vo.length, p.edit.steps.map(s => s.sub)]);
    if (key !== drawn) { drawn = key; main.innerHTML = editPage(p); wireEdit(p); }
    liveEdit(p);
    return;
  }
  const key = page + JSON.stringify(page === 'find' ? found : [S.projects, S.calendar, S.rules, S.settings]);
  if (key === drawn) return;
  drawn = key;
  main.innerHTML = ({ today, find, edit: () => noProject(), calendar, shorts, library: libraryPage, covers, stats, rules, settings }[page])();
  wire();
}

const head = (t, sub) => `<h1>${esc(t)}</h1><div class="sub">${sub || ''}</div>`;
const noProject = () => head('Edit Room') + `<div class="card empty">Nothing in the edit room yet.<br><br><button class="go" data-go="find">Find footage</button></div>`;
const projLine = p => { const d = p.clips.map(c => c.filmed).sort(); return `${p.clips.length} clips · filmed ${d.length ? day(d[0]) + (day(d[0]) !== day(d[d.length - 1]) ? ' – ' + day(d[d.length - 1]) : '') : ''}`; };

// ---------------------------------------------------------------- edit room
function editPage(p) {
  const o = p.outputs, v = o.final || o.rough;
  const kept = p.pieces.filter(x => x.keep);
  return `
  <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
    <div style="flex:1;min-width:240px">${head(p.title, projLine(p))}</div>
    <span class="pill" id="live"></span><b id="cutpos"></b>
  </div>
  <div class="grid">
    <div>
      <div class="card"><h2>Edit steps</h2><ul class="steps" id="steps"></ul></div>
      <div class="card"><h2>Your notes</h2>
        <div id="notes">${p.notes.map((n, i) => `<label style="color:var(--text);font-size:13px"><input type="checkbox" style="width:auto" data-note="${i}" ${n.done ? 'checked' : ''}> ${esc(n.text)}</label>`).join('')}</div>
        <textarea id="note" placeholder="e.g. take out the part where I drop the comb" style="margin-top:8px"></textarea>
        <button id="addnote" style="margin-top:8px">Add note</button>
        <div class="sub" style="font-size:12px;margin-top:8px">Notes are your checklist. To change the cut, use Take out / Put back under “The cut”, then Re-render.</div>
      </div>
    </div>
    <div>
      <div class="card" style="margin-top:16px">
        ${v ? `<video controls src="${media(v)}?${Date.now()}"></video>` : `<div class="empty" style="aspect-ratio:16/9;display:grid;place-items:center;background:#000;border-radius:10px">Your rough cut plays here as soon as it's rendered</div>`}
        <div class="status"><span id="status"></span></div>
        <div class="bar"><i id="bar" style="width:0"></i></div>
        <div style="display:flex;gap:10px;align-items:center;margin-top:14px;flex-wrap:wrap">
          <button id="rerender">Re-render rough cut</button>
          <button class="go" id="final">Render final 4K</button>
          <span class="sub">${kept.length} pieces · ${p.pieces.filter(x => x.keep && x.card).length} steps · music: ${esc(p.music || 'placeholder bed')}</span>
        </div>
      </div>
      <div class="card"><h2>The numbers</h2><div class="nums">
        <div><b>${fmt(p.raw_length)}</b><span>Raw footage</span></div>
        <div><b>${fmt(p.length)}</b><span>Finished video</span></div>
        <div><b>${fmt(kept.reduce((a, x) => a + x.b - x.a, 0))}</b><span>Footage kept</span></div>
        <div><b>${p.vo.length}</b><span>Voiceover spots</span></div>
        <div><b>${p.clips.length}</b><span>Clips</span></div>
      </div></div>
      <div class="card"><h2>Video</h2>
        <div class="tl" id="tl"></div>
        <div class="lab">VOICEOVER SPOTS</div><div class="tl" id="tlvo"></div>
        <div class="lab">STEPS</div><div class="tl" id="tlst"></div>
        <div class="legend">
          <span><i style="background:var(--talk)"></i>Talking · 1x</span>
          <span><i style="background:var(--hands)"></i>Hands-on · sped up 4–8x under music</span>
          <span><i style="background:var(--vo)"></i>Your voiceover spots</span>
          <span><i style="background:var(--music)"></i>Music (dips under talking)</span>
        </div>
      </div>
      <div class="card"><h2>The cut · take things out, put things back</h2>
        <div class="scroll" id="cuts">${p.pieces.map(x => `<div class="cut ${x.keep ? '' : 'out'}"><i style="width:10px;height:10px;border-radius:2px;background:${COLORS[x.kind]}"></i>
          <span>${x.t == null ? '—' : fmt(x.t)}</span><b>${esc(x.clip)}</b><span class="sub">${x.kind === 'talk' ? 'talking 1x' : `hands-on ${x.speed}x`} · ${fmt(x.a)}–${fmt(x.b)} of the clip${x.card ? ' · ' + esc(x.card.filter(Boolean).join(' – ')) : ''}</span>
          <button data-piece="${x.id}" data-keep="${x.keep ? 0 : 1}">${x.keep ? 'Take out' : 'Put back'}</button></div>`).join('') || '<div class="sub">The cutlist shows up here once the engine has listened to your clips.</div>'}</div>
      </div>
      <div class="card"><h2>Your footage · ${p.clips.length} clips</h2><div class="sub" style="margin-bottom:8px">Clips in this video</div>
        <div class="chips">${p.clips.map(c => `<span class="chip ${p.pieces.length && !kept.some(x => x.clip === c.name) ? 'off' : ''}">${esc(c.name)} · ${fmt(c.duration)}</span>`).join('')}</div></div>
      <div class="row">
        <div class="card"><h2>Step titles</h2><div class="sub" style="font-size:12px">One per line, in order. They appear on screen as STEP 1, STEP 2… and become your chapters.</div>
          <textarea id="stepnames" style="margin-top:8px" placeholder="Prep the hair&#10;Wig cap&#10;Slick it down & dry">${esc(p.steps.join('\n'))}</textarea><button id="savesteps" style="margin-top:8px">Save step titles</button></div>
        <div class="card"><h2>How to do the voiceover</h2><div class="scroll">${p.vo.map(v => `<div style="padding:5px 0;border-bottom:1px solid var(--line)"><b style="color:var(--vo)">${v.id}</b> · ${fmt(v.t)}–${fmt(v.t + v.len)} (${Math.round(v.len)}s) · ${esc(v.clip)} at ${v.speed}x<div class="sub" style="font-size:12px">${esc(v.say)}</div></div>`).join('') || '<div class="sub">Voiceover spots appear after the cutlist is built.</div>'}</div></div>
      </div>
      <div class="row">
        <div class="card"><h2>Products you used</h2><textarea id="products" placeholder="One per line">${esc(p.products.join('\n'))}</textarea><button id="saveproducts" style="margin-top:8px">Form the caption</button></div>
        <div class="card"><h2>Caption</h2><textarea id="caption" style="min-height:150px">${esc(p.caption)}</textarea>
          <div style="display:flex;gap:8px;margin-top:8px"><button id="savecaption">Save</button><button id="copycaption">Copy</button></div></div>
      </div>
      <div class="card"><h2>Captions</h2><div class="scroll">${p.captions.map(c => `<div><span class="sub">${fmt(c.a)}</span> ${esc(c.text)}</div>`).join('') || `<div class="sub">${esc(p.edit.steps.find(s => s.key === 'captions').sub)}</div>`}</div></div>
    </div>
  </div>`;
}

function liveEdit(p) {
  const e = p.edit, running = e.running;
  $('#live').className = 'pill' + (running ? ' live' : '');
  $('#live').innerHTML = running ? '<i></i>LIVE EDIT' : 'IDLE';
  $('#status').textContent = e.status;
  $('#status').className = e.status.startsWith('Stopped') ? 'err' : '';
  const frac = e.piece_n ? e.piece_i / e.piece_n : 0;
  $('#bar').style.width = (running ? frac * 100 : 0) + '%';
  $('#cutpos').textContent = p.length ? `Cut ${fmt(running && e.cut_t != null ? e.cut_t : p.length)} of ${fmt(p.length)}` : '';
  $('#steps').innerHTML = e.steps.map(s => `<li class="${s.state}"><span class="dot">${s.state === 'done' ? '✓' : ''}</span><span><b>${esc(s.label)}</b><small>${esc(s.sub)}</small></span></li>`).join('');
  $('#rerender').disabled = $('#final').disabled = running;
  const kept = p.pieces.filter(x => x.keep), L = p.length || 1;
  const rendering = running && ['rough', 'final'].includes(e.steps[e.step]?.key);
  $('#tl').innerHTML = kept.map((x, i) => `<i class="${rendering && i >= e.piece_i ? 'pending' : ''} ${rendering && i === e.piece_i - 1 ? 'now' : ''}" title="${esc(x.clip)} · ${x.kind === 'talk' ? 'talking' : 'hands-on ' + x.speed + 'x'}" data-t="${x.t}" style="left:${x.t / L * 100}%;width:${x.out / L * 100}%;background:${COLORS[x.kind]}"></i>`).join('');
  $('#tlvo').innerHTML = p.vo.map(v => `<i data-t="${v.t}" style="left:${v.t / L * 100}%;width:${v.len / L * 100}%;background:var(--vo)" title="${v.id} · ${Math.round(v.len)}s"></i>`).join('');
  $('#tlst').innerHTML = kept.filter(x => x.card).map(x => `<span class="st" data-t="${x.t}" style="left:${x.t / L * 100}%">${esc(x.card[0].replace('STEP ', ''))}</span>`).join('');
  main.querySelectorAll('.tl [data-t]').forEach(el => el.onclick = () => { const v = $('video'); if (v) { v.currentTime = +el.dataset.t; v.play(); } });
}

function wireEdit(p) {
  wire();
  const lines = id => $(id).value.split('\n');
  $('#rerender').onclick = () => post('edit');
  $('#final').onclick = () => confirm('Render the final from your original clips in 4K? This is the slow one.') && post('edit', { final: true });
  $('#addnote').onclick = () => $('#note').value.trim() && post('note', { text: $('#note').value });
  $('#savesteps').onclick = () => post('steps', { steps: lines('#stepnames') });
  $('#saveproducts').onclick = () => post('products', { products: lines('#products') });
  $('#savecaption').onclick = () => post('caption', { caption: $('#caption').value });
  $('#copycaption').onclick = () => navigator.clipboard.writeText($('#caption').value);
  main.querySelectorAll('[data-piece]').forEach(b => b.onclick = () => post('piece', { id: +b.dataset.piece, keep: b.dataset.keep === '1' }));
  main.querySelectorAll('[data-note]').forEach(c => c.onchange = () => post('note_done', { i: +c.dataset.note, done: c.checked }));
}

// ---------------------------------------------------------------- other pages
function today() {
  const p = cur(), t = new Date().toISOString().slice(0, 10);
  const due = S.calendar.filter(c => c.when.slice(0, 10) <= t && c.status !== 'posted');
  return head('Today', new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })) + `
  <div class="card"><h2>In the edit room</h2>${p ? `<b>${esc(p.title)}</b><div class="sub">${esc(p.edit.status)}</div><br><button class="go" data-go="edit">Open edit room</button>` : `<div class="sub">Nothing yet.</div><br><button class="go" data-go="find">Find footage</button>`}</div>
  <div class="card"><h2>Going out today</h2>${due.length ? calTable(due) : '<div class="sub">Nothing due today.</div>'}</div>`;
}

function find() {
  const f = findForm;
  return head('Find footage', 'Put in a memory card, say what you\'re looking for, and the engine pulls it.') + `
  <div class="card"><div class="row">
    <div><label>Card or folder</label><input id="f_source" value="${esc(f.source)}" placeholder="/Volumes/SD_CARD  or  D:\\DCIM"></div>
    <div><label>What are you looking for?</label><input id="f_keyword" value="${esc(f.keyword)}" placeholder="hair tutorial"></div>
    <div style="flex:.5"><label>Filmed from</label><input id="f_from" type="date" value="${f.from}"></div>
    <div style="flex:.5"><label>to</label><input id="f_to" type="date" value="${f.to}"></div>
  </div><br><button class="go" id="dofind">Find it</button></div>
  ${found ? `<div class="card"><h2>Found ${found.clips.length} clips · ${fmt(found.total)} picked · matched by ${found.matched_by}</h2>
    ${found.clips.length ? `<div class="scroll"><table>${found.clips.map((c, i) => `<tr><td><input type="checkbox" style="width:auto" data-clip="${i}" ${c.picked ? 'checked' : ''}></td><td><b>${esc(c.name)}</b></td><td>${day(c.filmed)}</td><td>${fmt(c.duration)}</td><td class="sub">${esc(c.path)}</td></tr>`).join('')}</table></div>
    <div class="row"><div><label>Video title</label><input id="f_title" value="${esc(f.title)}" placeholder="Hair tutorial – wig install (Nov 2022)"></div>
    <div><label>Step titles (optional, one per line)</label><textarea id="f_steps">${esc(f.steps)}</textarea></div></div>
    <br><button class="go" id="doimport">Upload &amp; start editing</button>` : '<div class="sub">No video files in that date range.</div>'}</div>` : ''}`;
}

const calTable = rows => `<table><tr><th>When</th><th>Platform</th><th>What</th><th>Video</th><th>Status</th><th></th></tr>${rows.map(c => `<tr>
  <td><input type="datetime-local" value="${c.when}" data-cal="${c.id}" style="width:auto"></td><td>${esc(c.platform)}</td><td>${esc(c.what)}</td><td class="sub">${esc(c.title)}</td>
  <td class="${c.status === 'needs connection' ? 'warn' : ''}">${esc(c.status)}</td><td>${c.status !== 'posted' ? `<button data-posted="${c.id}">Mark posted</button>` : ''}</td></tr>`).join('')}</table>`;

function calendar() {
  const rows = [...S.calendar].sort((a, b) => a.when.localeCompare(b.when));
  return head('Calendar', 'Every finished video gets a posting plan: long-form first, then a short a day on every other page.') +
    `<div class="card">${rows.length ? calTable(rows) : '<div class="sub">Finish a rough cut and its plan lands here.</div>'}</div>
    <div class="card"><h2>Auto-posting, comments &amp; DMs</h2><div class="sub">These need each platform account connected (see Settings). Until then the calendar is your queue: post the file, then press “Mark posted”.</div></div>`;
}

const eachProject = fn => Object.values(S.projects).map(fn).join('') || '<div class="card empty">Nothing here yet.</div>';

const shorts = () => head('Shorts & Reels', 'Vertical cuts made from each video, ready for Shorts, Reels, Facebook, TikTok and Lemon8.') + eachProject(p => `<div class="card"><h2>${esc(p.title)}</h2>
  <div class="thumbs tall">${(p.outputs.shorts || []).map((s, i) => `<div><video controls preload="metadata" src="${media(s.file)}"></video><div class="sub">Short ${i + 1} · ${Math.round(s.len)}s · from ${fmt(s.from)} · <a style="color:var(--accent)" href="${media(s.file)}" download>Download</a></div></div>`).join('') || '<div class="sub">Made after the rough cut.</div>'}</div></div>`);

const covers = () => head('Covers', 'Three cover options per video, pulled from the cut.') + eachProject(p => `<div class="card"><h2>${esc(p.title)}</h2>
  <div class="thumbs">${(p.outputs.covers || []).map(c => `<a href="${media(c)}" download><img src="${media(c)}?${encodeURIComponent(p.outputs.final || p.outputs.rough)}"></a>`).join('') || '<div class="sub">Made after the rough cut.</div>'}</div></div>`);

const libraryPage = () => head('Library', esc(S.settings.library)) + `<div class="card">${Object.keys(S.projects).length ? `<table><tr><th>Video</th><th>Clips</th><th>Raw</th><th>Finished</th><th>Status</th><th></th></tr>
  ${Object.values(S.projects).map(p => `<tr><td><b>${esc(p.title)}</b><div class="sub">${projLine(p)}</div></td><td>${p.clips.length}</td><td>${fmt(p.raw_length)}</td><td>${fmt(p.length)}</td>
  <td>${p.outputs.final ? 'Final 4K' : p.outputs.rough ? 'Rough cut' : 'New'}</td><td><button data-open="${p.id}">Open</button> ${p.outputs.final ? `<a style="color:var(--accent)" href="${media(p.outputs.final)}" download>Download 4K</a>` : ''}</td></tr>`).join('')}</table>` : '<div class="sub">Nothing yet.</div>'}</div>`;

function stats() {
  const s = S.stats;
  return head('Stats', 'What the engine has done for you so far.') + `<div class="card"><div class="nums">
    <div><b>${s.videos}</b><span>Videos</span></div><div><b>${s.clips}</b><span>Clips sorted</span></div>
    <div><b>${fmt(s.raw)}</b><span>Raw footage watched</span></div><div><b>${fmt(s.kept)}</b><span>Finished minutes</span></div>
    <div><b>${s.shorts}</b><span>Shorts &amp; Reels</span></div><div><b>${s.covers}</b><span>Covers</span></div>
    <div><b>${s.scheduled}</b><span>Posts planned</span></div><div><b>${s.finals}</b><span>Finals in 4K</span></div></div></div>
  <div class="card"><h2>Views, followers &amp; engagement</h2><div class="sub">Platform numbers show up here once the accounts are connected (see Settings).</div></div>`;
}

const RULES = [['silence_db', 'Quieter than this (dB) counts as not talking'], ['min_handson', 'Quiet for this many seconds = hands-on (sped up)'],
  ['max_pause', 'Pauses longer than this (seconds) get cut out'], ['min_talk', 'Ignore sounds shorter than this (seconds)'],
  ['speed_short', 'Speed for hands-on under 20s'], ['speed_medium', 'Speed for hands-on 20–60s'], ['speed_long', 'Speed for hands-on over 60s'],
  ['music_under_talk', 'Music volume under talking (0–1)'], ['music_under_handson', 'Music volume under hands-on (0–1)'], ['short_seconds', 'Length of each Short / Reel (seconds)']];
const rules = () => head('Sorting rules', 'The parameters the engine edits by. Change one, then Re-render.') + `<div class="card"><div class="row" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr))">
  ${RULES.map(([k, l]) => `<div><label>${l}</label><input type="number" step="any" data-rule="${k}" value="${S.rules[k]}"></div>`).join('')}</div>
  <label>Footage labels — a word you search for, then the words to look for in file and folder names</label>
  <textarea id="labels">${esc(Object.entries(S.rules.labels).map(([k, v]) => `${k}: ${v.join(', ')}`).join('\n'))}</textarea><br><br><button class="go" id="saverules">Save rules</button>
  <div class="sub" style="margin-top:10px">Changing how talking is detected only affects new videos; speeds and music apply on the next re-render of a new cutlist.</div></div>`;

const settings = () => head('Settings') + `<div class="card">
  <label>Library folder (where uploads, cuts, shorts and covers are kept)</label><input id="s_library" value="${esc(S.settings.library)}">
  <label>Music file (leave empty for the placeholder bed)</label><input id="s_music" value="${esc(S.settings.music_path)}" placeholder="/Users/you/Music/track.mp3">
  <label>Usual posting hour (0–23)</label><input id="s_hour" type="number" min="0" max="23" value="${S.settings.post_hour}"><br><br><button class="go" id="savesettings">Save</button></div>
  <div class="card"><h2>Pages</h2><table>${Object.entries(S.settings.platforms).map(([n, v]) => `<tr><td><b>${n}</b></td><td class="${v.connected ? '' : 'warn'}">${v.connected ? 'Connected' : 'Not connected'}</td></tr>`).join('')}</table>
  <div class="sub" style="margin-top:10px">Posting, comment replies, DMs and platform stats need each platform's own developer app and login. That hookup isn't built into this version.</div></div>`;

function wire() {
  main.querySelectorAll('[data-go]').forEach(b => b.onclick = () => go(b.dataset.go));
  main.querySelectorAll('[data-open]').forEach(b => b.onclick = async () => { await post('open', { project: b.dataset.open }); go('edit'); });
  main.querySelectorAll('[data-cal]').forEach(i => i.onchange = () => post('calendar', { id: i.dataset.cal, when: i.value }));
  main.querySelectorAll('[data-posted]').forEach(b => b.onclick = () => post('calendar', { id: b.dataset.posted, status: 'posted' }));
  main.querySelectorAll('[data-clip]').forEach(c => c.onchange = () => { found.clips[+c.dataset.clip].picked = c.checked; });
  const keep = () => ['source', 'keyword', 'from', 'to', 'title', 'steps'].forEach(k => { const el = $('#f_' + k); if (el) findForm[k] = el.value; });
  if ($('#dofind')) $('#dofind').onclick = async () => {
    keep(); $('#dofind').textContent = 'Looking…';
    try { found = await post('find', findForm); if (!findForm.title) findForm.title = findForm.keyword; } finally { drawn = ''; render(); }
  };
  if ($('#doimport')) $('#doimport').onclick = async () => {
    keep(); $('#doimport').textContent = 'Uploading…'; $('#doimport').disabled = true;
    try { await post('import', { title: findForm.title, steps: findForm.steps.split('\n'), paths: found.clips.filter(c => c.picked).map(c => c.path) }); found = null; go('edit'); }
    catch (e) { drawn = ''; render(); }
  };
  if ($('#saverules')) $('#saverules').onclick = () => {
    const r = { labels: {} };
    main.querySelectorAll('[data-rule]').forEach(i => r[i.dataset.rule] = +i.value);
    $('#labels').value.split('\n').forEach(l => { const [k, v] = l.split(':'); if (k && v) r.labels[k.trim().toLowerCase()] = v.split(',').map(x => x.trim().toLowerCase()).filter(Boolean); });
    post('rules', { rules: r });
  };
  if ($('#savesettings')) $('#savesettings').onclick = () => post('settings', { library: $('#s_library').value, music_path: $('#s_music').value, post_hour: +$('#s_hour').value });
}

const start = location.pathname.replace(/^\/|\.html$/g, '');
refresh().then(() => go(TITLES[start] ? start : cur() ? 'edit' : 'today'));
setInterval(() => refresh().catch(() => {}), 1000);
