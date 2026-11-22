// The PipTV window. It shows what /api/state says and sends what the user asks to /api/<action>.
// No framework: every second the page is rebuilt as text and `morph` changes only what is different,
// so text being typed and menus being used are left alone.
'use strict';

const S = { data: null, view: 'home', lang: 'en', more: false, modal: null, toast: null, offline: false, dragging: 0, report: '' };
const VIEWS = ['home', 'add', 'library', 'settings'];

// ---------------------------------------------------------------- talking to the program
const startup = new URLSearchParams(location.hash.slice(1));
const TOKEN = startup.get('token') || sessionStorage.getItem('piptv-token') || '';
sessionStorage.setItem('piptv-token', TOKEN);
if (VIEWS.includes(startup.get('view'))) S.view = startup.get('view');
history.replaceState(null, '', location.pathname);

async function api(action, body) {
  try {
    const answer = await fetch('/api/' + action, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-PipTV-Token': TOKEN }, body: JSON.stringify(body || {}),
    });
    const data = await answer.json();
    refresh();
    return data;
  } catch (error) {
    S.offline = true;
    render();
    return { ok: false };
  }
}

async function refresh() {
  try {
    const answer = await fetch('/api/state', { headers: { 'X-PipTV-Token': TOKEN } });
    if (!answer.ok) throw new Error(answer.status);
    S.data = await answer.json();
    S.lang = (S.data.language || 'en').slice(0, 2).toLowerCase();
    if (!window.I18N[S.lang]) S.lang = 'en';
    document.documentElement.lang = S.data.language || 'en';
    S.offline = false;
    onState();
  } catch (error) {
    S.offline = true;
  }
  render();
}

function loop() {      // faster while something is moving: a conversion, or a window that waits for the TV
  const lively = S.data && (S.data.jobs.running || S.data.jobs.analyzing || ['tv', 'diag', 'ecp'].includes(S.modal));
  refresh().finally(() => setTimeout(loop, lively ? 500 : 1200));
}

// ---------------------------------------------------------------- words, times and sizes
function t(key, params) {
  const table = window.I18N[S.lang] || window.I18N.en;
  let text = params && params.count === 1 && table[key + '_1'] !== undefined ? table[key + '_1'] : table[key];
  if (text === undefined) text = window.I18N.en[key] !== undefined ? window.I18N.en[key] : key;
  return text.replace(/\{(\w+)\}/g, (_, name) => (params && params[name] !== undefined ? params[name] : ''));
}

const esc = (value) => String(value == null ? '' : value).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function fmtTime(seconds) {
  seconds = Math.max(0, Math.round(seconds || 0));
  if (seconds < 55) return t('t_sec', { n: Math.max(5, Math.ceil(seconds / 5) * 5) });
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return t('t_min', { n: minutes });
  const h = Math.floor(minutes / 60), m = minutes % 60;
  return m ? t('t_hour', { h, m }) : t('t_hour_only', { h });
}

function fmtDuration(seconds) {
  seconds = Math.round(seconds || 0);
  if (seconds < 60) return t('t_sec', { n: seconds });
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return t('t_min', { n: minutes });
  const h = Math.floor(minutes / 60), m = minutes % 60;
  return m ? t('t_hour', { h, m }) : t('t_hour_only', { h });
}

function fmtSize(bytes) {
  const number = (value, digits) => value.toLocaleString(S.lang === 'pt' ? 'pt-BR' : 'en-US',
    { minimumFractionDigits: digits, maximumFractionDigits: digits });
  if (!bytes) return '0 MB';
  const mb = bytes / 1048576;
  if (mb < 1000) return number(Math.max(1, mb), 0) + ' MB';
  return number(mb / 1024, mb < 10240 ? 1 : 0) + ' GB';
}

const LANG_KEYS = { por: 'pt', pob: 'pt', pt: 'pt', eng: 'en', en: 'en', spa: 'es', es: 'es', fre: 'fr', fra: 'fr',
  fr: 'fr', ger: 'de', deu: 'de', de: 'de', ita: 'it', it: 'it', jpn: 'ja', ja: 'ja' };
function langName(code) {
  const key = LANG_KEYS[(code || '').toLowerCase()];
  if (key) return t('lang_' + key);
  return !code || code === 'und' ? t('sub_unknown') : code.toUpperCase();
}

function subtitleLabel(option) {
  if (option.key === 'none') return t('sub_none');
  if (option.file) return t('sub_file', { file: option.file });
  const flags = (option.default ? ` [${t('sub_default')}]` : '') + (option.forced ? ` [${t('sub_forced')}]` : '');
  return langName(option.language) + (option.title ? ' · ' + option.title : '') + (option.codec ? ` (${option.codec})` : '') + flags;
}

const reason = (r) => t('r_' + r.code, r);
const shortPath = (path) => {
  const parts = String(path).split(/[\\/]/).filter(Boolean);
  return parts.length > 3 ? '…\\' + parts.slice(-3).join('\\') : path;
};

// ---------------------------------------------------------------- pieces of the page
const ICONS = {
  home: '<svg viewBox="0 0 24 24"><path d="M4 11.5 12 4l8 7.5V20a1 1 0 0 1-1 1h-4.5v-6h-5v6H5a1 1 0 0 1-1-1z"/></svg>',
  add: '<svg viewBox="0 0 24 24"><path d="M12 4v16M4 12h16" stroke-width="2.6" stroke-linecap="round" fill="none" stroke="currentColor"/></svg>',
  library: '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="6.5" height="16" rx="1.4"/><rect x="13.5" y="4" width="6.5" height="16" rx="1.4"/></svg>',
  settings: '<svg viewBox="0 0 24 24"><path d="M5 7h9M18 7h1M5 17h1M10 17h9" stroke-width="2.2" stroke-linecap="round" fill="none" stroke="currentColor"/><circle cx="16" cy="7" r="2.4" fill="none" stroke="currentColor" stroke-width="2.2"/><circle cx="8" cy="17" r="2.4" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
  power: '<svg viewBox="0 0 24 24"><path d="M12 3v9" stroke-width="2.4" stroke-linecap="round" fill="none" stroke="currentColor"/><path d="M6.6 6.8a8 8 0 1 0 10.8 0" stroke-width="2.4" stroke-linecap="round" fill="none" stroke="currentColor"/></svg>',
  close: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18" stroke-width="2.2" stroke-linecap="round" fill="none" stroke="currentColor"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="M5 12.5 10 17.5 19 7.5" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" fill="none" stroke="currentColor"/></svg>',
  drop: '<svg viewBox="0 0 48 48"><path d="M24 30V8M15 17l9-9 9 9" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="none" stroke="currentColor"/><path d="M8 30v7a3 3 0 0 0 3 3h26a3 3 0 0 0 3-3v-7" stroke-width="3" stroke-linecap="round" fill="none" stroke="currentColor"/></svg>',
};

function select(change, id, value, options, disabled) {
  const items = options.map(([v, label]) => `<option value="${esc(v)}"${String(v) === String(value) ? ' selected' : ''}>${esc(label)}</option>`).join('');
  return `<select data-change="${change}" data-id="${esc(id)}" data-value="${esc(value)}"${disabled ? ' disabled' : ''}>${items}</select>`;
}

function sideHtml(d) {
  const q = d.jobs;
  const nav = VIEWS.map((v) => {
    const badge = v === 'add' && q.count ? `<span class="pill">${q.count}</span>` : '';
    const current = S.view === v || (v === 'library' && S.view === 'title');
    return `<button class="nav-item${current ? ' current' : ''}" data-action="view" data-view="${v}">${ICONS[v]}<span>${t('nav_' + v)}</span>${badge}</button>`;
  }).join('');
  const state = q.running && !q.paused ? ['busy', t('side_busy')] : d.server.on ? ['on', t('side_on')] : ['off', t('side_off')];
  return `<img class="logo" src="/logo.png" alt="PipTV"><nav>${nav}</nav>
    <div class="side-foot"><span class="dot ${state[0]}"></span>${esc(state[1])}</div>`;
}

// ---- Home
function homeHtml(d) {
  const s = d.server, lib = d.library, q = d.jobs;
  let problem = '';
  if (s.error === 'already_on') problem = `<p class="alert">${t('power_error_already')}</p>`;
  else if (s.error) problem = `<p class="alert">${esc(s.error === 'port_busy' ? t('power_error_port', { port: s.wanted }) : t('power_error', { error: s.error }))}</p>`;
  const moved = s.on && s.port !== s.wanted ? `<p class="fine" id="port-moved">${esc(t('port_moved', { wanted: s.wanted, port: s.port }))}</p>` : '';
  const fine = s.on ? `<p class="fine">${esc(t('address', { address: s.short }))}${s.watching ? ' · ' + esc(t('watching')) : ''}${d.awake ? ' · ' + esc(t('awake')) : ''}</p>${moved}` : '';
  let counts;
  if (lib.titles == null) counts = t('library_reading');
  else if (!lib.videos) counts = t('library_empty');
  else if (lib.titles === 1 && lib.videos === 1) counts = t('library_one');
  else counts = t('library_counts', { titles: lib.titles, videos: lib.videos, count: lib.titles });
  let activity = '';
  const current = q.groups.flatMap((g) => g.jobs).find((j) => j.state === 'running' || j.state === 'paused');
  if (current) {
    activity = `<section class="card activity"><div><strong>${esc(t(q.paused ? 'activity_paused' : 'activity_running', { name: current.name }))}</strong>
      <div class="bar"><i style="width:${(current.progress * 100).toFixed(1)}%"></i></div></div>
      <button class="btn" data-action="view" data-view="add">${t('activity_see')}</button></section>`;
  } else if (q.pending && !q.finished) {
    activity = `<section class="card activity"><div><strong>${esc(t('activity_waiting', { count: q.pending }))}</strong></div>
      <button class="btn" data-action="view" data-view="add">${t('activity_see')}</button></section>`;
  }
  return `<header class="page-head"><h1>${t('home_title')}</h1></header>
  <section class="hero ${s.on ? 'on' : 'off'}">
    <div class="hero-text">
      <div class="eyebrow">${t(s.on ? 'power_on_eyebrow' : 'power_off_eyebrow')}</div>
      <h2>${t(s.on ? 'power_on_title' : 'power_off_title')}</h2>
      <p>${t(s.on ? 'power_on_text' : 'power_off_text')}</p>${problem}${fine}
    </div>
    <button class="power${s.on ? ' on' : ''}" id="power" data-action="power" data-on="${s.on ? 0 : 1}">${ICONS.power}<span>${t(s.on ? 'power_turn_off' : 'power_turn_on')}</span></button>
  </section>
  ${activity}
  <div class="cards">
    <section class="card" id="card-library"><h3>${t('library_title')}</h3>
      <p class="big">${esc(counts)}</p>
      <p class="fine path" title="${esc(lib.folder)}">${esc(lib.folder)}</p>
      <div class="row"><button class="btn primary" data-action="view" data-view="add">${t('library_add')}</button>
      <button class="btn" data-action="view" data-view="library">${t('library_see')}</button></div></section>
    <section class="card" id="card-tv"><h3>${t('tv_title')}</h3>${tvHtml(d)}</section>
  </div>`;
}

// ---- Add
function jobSideHtml(job) {
  const plan = job.plan;
  if (job.state === 'analyzing') return `<span class="muted">${t('badge_analyzing')}</span>`;
  if (job.state === 'error') {
    const error = job.error || { code: 'unknown' };
    const copy = error.detail ? `<button class="link" data-action="copy" data-text="${esc(error.detail)}">${t('copy_details')}</button>` : '';
    return `<span class="bad">${esc(t('e_' + error.code))}</span>${copy}`;
  }
  if (job.state === 'waiting') return `<span class="muted">${t('s_waiting')}</span>`;
  if (job.state === 'running' || job.state === 'paused') {
    const left = job.left != null && job.state === 'running' ? ' · ' + t('s_left', { time: fmtTime(job.left) }) : '';
    const label = job.state === 'paused' ? t('s_paused') : t('s_running', { percent: Math.floor(job.progress * 100) }) + left;
    return `<div class="bar"><i style="width:${(job.progress * 100).toFixed(1)}%"></i></div><span class="muted">${esc(label)}</span>`;
  }
  if (job.state === 'done') {
    return `<span class="good">${ICONS.check}${t('s_done')}</span><span class="muted">${esc(t('s_took', { time: fmtTime(job.took) }))} · ${fmtSize(job.size)}</span>`;
  }
  if (job.state === 'skipped') return `<span class="muted">${t('s_skipped')}</span>`;
  if (job.exists && !job.redo) {
    return `<span class="muted">${t('exists')}</span><button class="link" data-action="redo" data-id="${job.id}" data-redo="1">${t('redo')}</button>`;
  }
  const estimate = plan ? `<span class="muted">${esc(t('about', { time: fmtTime(plan.seconds) }))} · ${esc(t('size_about', { size: fmtSize(plan.size) }))}</span>` : '';
  const undo = job.redo ? `<button class="link" data-action="redo" data-id="${job.id}" data-redo="0">${t('redo_undo')}</button>` : '';
  return estimate + undo;
}

function jobHtml(job, showReasons, editable) {
  const plan = job.plan;
  const badge = !plan || !showReasons ? '' : `<span class="badge ${plan.video}">${t('badge_' + plan.video)}</span>`;
  const meta = job.video ? `${esc(job.video)} · ${fmtDuration(job.duration)} · ${esc(job.audio)}` : '';
  const reasons = plan && showReasons ? `<ul class="reasons">${plan.reasons.map((r) => `<li>${esc(reason(r))}</li>`).join('')}</ul>` : '';
  let subtitle = '';
  const burnable = plan && job.subtitles && (plan.subtitles === 'burn' || job.subtitles.some((o) => o.kind === 'ass' || o.kind === 'image'));
  if (burnable && editable) {
    subtitle = `<label class="inline">${t('sub_label')} ${select('subtitle', job.id, job.choice, job.subtitles.map((o) => [o.key, subtitleLabel(o)]))}</label>`;
  }
  const note = job.note ? `<p class="fine">${esc(t('note_' + job.note))}</p>` : '';
  const remove = job.state === 'done' || job.state === 'skipped' ? '' :
    `<button class="icon" title="${t('remove')}" aria-label="${t('remove')}" data-action="remove" data-id="${job.id}">${ICONS.close}</button>`;
  return `<div class="job ${job.state}" id="job-${job.id}">
    <div class="job-main"><div class="job-name">${badge}<span title="${esc(job.path)}">${esc(job.name)}</span></div>
      <div class="fine">${meta}</div>${reasons}${subtitle}${note}</div>
    <div class="job-side">${jobSideHtml(job)}</div>${remove}</div>`;
}

function groupHtml(group) {
  const jobs = group.jobs;
  const editable = jobs.every((j) => ['analyzing', 'ready', 'error'].includes(j.state));
  const planned = jobs.filter((j) => j.plan);
  const signature = (j) => JSON.stringify([j.plan.video, j.plan.reasons]);
  const same = planned.length > 1 && planned.length === jobs.length && planned.every((j) => signature(j) === signature(planned[0]));
  const kinds = ['movie', 'series', 'other'].map((k) => [k, t('kind_' + k)]);
  const extra = group.kind === 'movie'
    ? `<label>${t('field_year')}<input class="short" inputmode="numeric" maxlength="4" data-change="group-year" data-id="${group.id}" value="${esc(group.year == null ? '' : group.year)}"${editable ? '' : ' disabled'}></label>`
    : group.kind === 'series'
      ? `<label>${t('field_season')}<input class="short" inputmode="numeric" maxlength="2" data-change="group-season" data-id="${group.id}" value="${esc(group.season == null ? '' : group.season)}"${editable ? '' : ' disabled'}></label>`
      : '';
  const common = same ? `<div class="common"><span class="badge ${planned[0].plan.video}">${t('badge_' + planned[0].plan.video)}</span>
      <span class="fine">${esc(t('videos', { count: jobs.length }))} · ${t('all_same')}</span>
      <ul class="reasons">${planned[0].plan.reasons.map((r) => `<li>${esc(reason(r))}</li>`).join('')}</ul></div>` : '';
  return `<section class="group" id="group-${group.id}">
    <div class="group-head">
      <label>${select('group-kind', group.id, group.kind, kinds, !editable)}</label>
      <label class="grow">${t('field_name')}<input data-change="group-title" data-id="${group.id}" value="${esc(group.title)}"${editable ? '' : ' disabled'}></label>
      ${extra}
    </div>
    <p class="fine dest">${t('goes_to')}: <button class="link" data-action="open" data-path="${esc(group.folder)}" title="${esc(group.folder)}">${esc(shortPath(group.folder))}</button></p>
    ${matchHtml(group, editable)}
    ${common}
    <div class="jobs">${jobs.map((j) => jobHtml(j, !same, editable)).join('')}</div>
  </section>`;
}

function optionsHtml(d) {
  const o = d.jobs.options, e = d.encoders;
  const chosenName = e.names[e.chosen] || '';
  const encoderOptions = [['auto', t('o_encoder_auto', { name: chosenName })]].concat(
    e.available.map((k) => [k, e.names[k] + (e.beta.includes(k) ? ` (${t('o_encoder_beta')})` : '')]));
  const one = (key, values) => `<label>${t('o_' + key)}${select('option', key, o[key], values.map((v) => [v, t(`o_${key}_${v}`)]), d.jobs.running)}</label>`;
  return `<div class="options">${one('quality', ['high', 'standard', 'compact'])}${one('resolution', ['1080', 'original'])}
    ${one('mode', ['auto', 'burn', 'separate'])}<label>${t('o_encoder')}${select('option', 'encoder', o.encoder, encoderOptions, d.jobs.running)}</label>
    <p class="fine hint">${t('o_hint')}</p></div>`;
}

function barHtml(d) {
  const q = d.jobs;
  if (!q.count) return '';
  const total = q.count, finishedCount = q.done + q.skipped + q.failed;
  let text, buttons, extra = '';
  if (q.running) {
    text = `<strong>${esc(t(q.paused ? 'bar_paused' : 'bar_running', { done: finishedCount, total }))}</strong>` +
      (q.paused ? '' : ` <span class="fine">${esc(t('s_left', { time: fmtTime(q.seconds) }))}</span>`);
    buttons = `<button class="btn" data-action="${q.paused ? 'resume' : 'pause'}">${t(q.paused ? 'resume' : 'pause')}</button>
      <button class="btn danger" data-action="stop" title="${t('stop_hint')}">${t('stop')}</button>`;
  } else if (q.finished) {
    const failed = q.failed ? ` <span class="bad">${esc(t('bar_failed', { count: q.failed }))}</span>` : '';
    text = `<strong class="good">${esc(t('bar_finished', { count: q.done }))}</strong> <span class="fine">${t(d.server.on ? 'bar_finished_on' : 'bar_finished_off')}</span>${failed}`;
    buttons = `<button class="btn" data-action="clear">${t('clear')}</button>`;
  } else if (q.analyzing) {
    text = `<strong>${esc(t('bar_analyzing', { count: q.analyzing }))}</strong>`;
    buttons = `<button class="btn primary" disabled>${t('start')}</button>`;
  } else if (q.pending) {
    const free = q.free != null ? ' · ' + t('bar_free', { free: fmtSize(q.free) }) : '';
    text = `<strong>${esc(t('bar_ready', { count: q.pending }))}</strong>
      <span class="fine">${esc(t('about', { time: fmtTime(q.seconds) }))} · ${esc(t('size_about', { size: fmtSize(q.size) }))}${esc(free)}</span>`;
    if (!q.enough_space) extra = `<p class="alert">${t('bar_no_space')}</p>`;
    buttons = `<button class="btn" data-action="more">${t(S.more ? 'fewer_options' : 'more_options')}</button>
      <button class="btn primary" id="start" data-action="start">${t('start')}</button>`;
  } else {
    const failed = q.failed ? `<span class="bad">${esc(t('bar_failed', { count: q.failed }))}</span>` : esc(t('bar_nothing'));
    text = `<strong>${failed}</strong>`;
    buttons = `<button class="btn" data-action="clear" data-all="1">${t('clear')}</button>`;
  }
  return `<footer class="bar-bottom" id="bar">${extra}${S.more && !q.finished ? optionsHtml(d) : ''}
    <div class="bar-line"><div class="bar-text">${text}</div><div class="row">${buttons}</div></div></footer>`;
}

function addHtml(d) {
  const q = d.jobs;
  const choose = d.dialogs
    ? `<button class="btn" data-action="choose" data-kind="files">${t('choose_files')}</button>
       <button class="btn" data-action="choose" data-kind="folder">${t('choose_folder')}</button>`
    : `<div class="path-box"><input id="path-input" placeholder="${t('path_label')}" aria-label="${t('path_label')}">
       <button class="btn" data-action="add-path">${t('path_add')}</button></div>`;
  const missing = q.ffmpeg_missing ? `<p class="alert">${t('ffmpeg_missing')}</p>` : '';
  if (!q.count) {
    return `<header class="page-head"><h1>${t('add_title')}</h1></header>${missing}
      <section class="dropzone">${ICONS.drop}<h2>${t('drop_title')}</h2><p>${t('drop_text')}</p>
      <div class="row center">${choose}</div>${d.dialogs ? '' : `<p class="fine">${t('path_hint')}</p>`}</section>`;
  }
  return `<header class="page-head"><h1>${t('add_title')}</h1><div class="row">${q.running || q.finished ? '' : choose}</div></header>
    ${missing}<div class="groups">${q.groups.map(groupHtml).join('')}</div>${barHtml(d)}`;
}

// ---- Settings
function settingsHtml(d) {
  const s = d.settings, e = d.encoders;
  const languages = s.languages.map((l) => [l, l === 'auto' ? t('set_language_auto') : l === 'pt-BR' ? 'Português (Brasil)' : 'English']);
  const subtitleLanguages = s.subtitle_languages.map((l) => [l, t('lang_' + l)]);
  const encoders = Object.keys(e.names).map((k) => {
    const works = e.available.includes(k);
    const beta = works && e.beta.includes(k) ? ` · ${t('o_encoder_beta')}` : '';
    return `<li class="${works ? 'good' : 'muted'}">${esc(e.names[k])}: ${t(works ? 'set_encoders_works' : 'set_encoders_no')}${beta}</li>`;
  }).join('');
  return `<header class="page-head"><h1>${t('settings_title')}</h1></header>
  ${coversHtml(d, false)}
  <section class="card setting"><div><h3>${t('set_library')}</h3><p class="fine">${t('set_library_hint')}</p>
      <p class="path" title="${esc(s.library)}">${esc(s.library)}</p></div>
    <div class="row">${d.dialogs ? `<button class="btn" data-action="choose-library">${t('set_library_change')}</button>` : ''}
      <button class="btn" data-action="open" data-path="">${t('set_open')}</button></div></section>
  <section class="card setting"><div><h3>${t('set_language')}</h3></div>${select('setting', 'language', s.language, languages)}</section>
  <section class="card setting"><div><h3>${t('set_subtitle_language')}</h3><p class="fine">${t('set_subtitle_language_hint')}</p></div>
    ${select('setting', 'subtitle_language', s.subtitle_language, subtitleLanguages)}</section>
  <section class="card"><h3>${t('set_encoders')}</h3><ul class="plain">${encoders}</ul></section>
  <section class="card setting"><div><h3>${t('set_about')}</h3><p class="fine">${esc(t('set_version', { version: d.version }))}</p>
      <p class="fine path" title="${esc(s.data)}">${t('set_data')}: ${esc(s.data)}</p></div>
    <button class="btn" data-action="open" data-path="${esc(s.data)}">${t('set_open')}</button></section>
  <section class="card setting" id="card-report"><div><h3>${t('report_title')}</h3><p class="fine">${t('report_hint')}</p></div>
    <button class="btn" data-action="report">${t('report_copy')}</button></section>`;
}

// ---- Modal and toast
function modalHtml(d) {       // the TV's windows are in tv.js, the Library's in library.js
  if (S.modal === 'report') {   // the clipboard was not available: the text is shown, to be copied by hand
    return `<div class="veil" data-action="modal-close"></div><div class="modal wide" role="dialog" aria-modal="true">
      <h2>${t('report_title')}</h2><p class="fine">${t('report_by_hand')}</p>
      <textarea id="report-text" readonly rows="14" data-keep="1">${esc(S.report)}</textarea>
      <div class="row end"><button class="btn primary" data-action="modal-close">${t('close')}</button></div></div>`;
  }
  return ['tv', 'diag', 'ecp'].includes(S.modal) ? tvModalHtml(d) : libraryModalHtml(d);
}

function toast(text) {
  S.toast = { text, until: Date.now() + 3000 };
  render();
  setTimeout(render, 3100);
}

// ---------------------------------------------------------------- putting it on the screen
function morph(from, to) {
  for (const attribute of Array.from(from.attributes)) if (!to.hasAttribute(attribute.name)) from.removeAttribute(attribute.name);
  for (const attribute of Array.from(to.attributes)) if (from.getAttribute(attribute.name) !== attribute.value) from.setAttribute(attribute.name, attribute.value);
  const typing = document.activeElement === from;
  if (from.tagName === 'INPUT' || from.tagName === 'TEXTAREA') {
    if (from.type === 'checkbox') { if (!typing) from.checked = to.hasAttribute('checked'); return; }
    if (!typing && !from.dataset.keep && from.value !== to.value) from.value = to.value;
    return;
  }
  morphChildren(from, to);
  if (from.tagName === 'SELECT' && !typing) from.value = to.dataset.value;
}

function morphChildren(from, to) {
  const wanted = Array.from(to.childNodes);
  wanted.forEach((node, index) => {
    let current = from.childNodes[index];
    if (node.nodeType === 1 && node.id && (!current || current.id !== node.id)) {
      const moved = Array.from(from.children).find((child) => child.id === node.id);
      if (moved) { from.insertBefore(moved, current || null); current = moved; }
    }
    if (!current) { from.appendChild(node.cloneNode(true)); return; }
    if (current.nodeType !== node.nodeType || current.nodeName !== node.nodeName || (current.id || '') !== (node.id || '')) {
      from.replaceChild(node.cloneNode(true), current);
    } else if (node.nodeType === 1) {
      morph(current, node);
    } else if (current.nodeValue !== node.nodeValue) {
      current.nodeValue = node.nodeValue;
    }
  });
  while (from.childNodes.length > wanted.length) from.removeChild(from.lastChild);
}

function put(id, html) {
  const fresh = document.createElement('div');
  fresh.innerHTML = html;
  morphChildren(document.getElementById(id), fresh);
}

function render() {
  const d = S.data;
  if (!d) return;
  document.getElementById('app').className = 'app view-' + S.view;
  put('side', sideHtml(d));
  const pages = { add: addHtml, settings: settingsHtml, library: libraryHtml, title: titleHtml };
  put('main', (pages[S.view] || homeHtml)(d));
  put('modal-root', modalHtml(d));
  const live = S.toast && S.toast.until > Date.now() ? S.toast.text : S.offline ? t('offline') : '';
  put('toast-root', live ? `<div class="toast${S.offline ? ' bad' : ''}">${esc(live)}</div>` : '');
  put('drop-veil', S.dragging > 0 ? `<div class="drop-veil">${ICONS.drop}<h2>${t('drop_release')}</h2></div>` : '');
}

// ---------------------------------------------------------------- what the user does
async function added(answer) {
  const result = (answer && answer.result) || {};
  if (result.cancelled) return;
  if (result.added) toast(t('added_toast', { count: result.added }));
  else if (result.found) toast(t('already_listed'));
  else if (!result.no_dialog) toast(t('none_found'));
}

const ACTIONS = {
  view: (el) => {
    S.view = el.dataset.view;
    if (S.view === 'library') loadLibrary();
    render();
    document.getElementById('main').scrollTop = 0;
  },
  power: (el) => api('power', { on: el.dataset.on === '1' }),
  open: (el) => api('open_folder', el.dataset.path ? { path: el.dataset.path } : {}),
  choose: async (el) => { S.view = 'add'; added(await api('choose', { kind: el.dataset.kind })); },
  'add-path': async () => {
    const input = document.getElementById('path-input');
    const path = input.value.trim().replace(/^"|"$/g, '');
    if (!path) return;
    input.value = '';
    added(await api('add', { paths: [path] }));
  },
  remove: (el) => api('remove', { id: el.dataset.id }),
  redo: (el) => api('item', { id: el.dataset.id, redo: el.dataset.redo === '1' }),
  start: () => { S.more = false; api('start'); },
  pause: () => api('pause'), resume: () => api('resume'), stop: () => api('stop'),
  clear: (el) => api('clear', { all: el.dataset.all === '1' }),
  more: () => { S.more = !S.more; render(); },
  copy: async (el) => { try { await navigator.clipboard.writeText(el.dataset.text); toast(t('copied')); } catch (error) { /* no clipboard */ } },
  'choose-library': () => api('choose_library'),
  'modal-close': () => { S.modal = null; render(); },
  report: async () => {
    const answer = await api('report');
    S.report = (answer.result && answer.result.text) || '';
    try {
      await navigator.clipboard.writeText(S.report);
      toast(t('report_copied'));
    } catch (error) {
      S.modal = 'report';
      render();
      const box = document.getElementById('report-text');
      if (box) { box.value = S.report; box.select(); }
    }
  },
};

const CHANGES = {
  'group-kind': (el) => api('group', { id: el.dataset.id, kind: el.value }),
  'group-title': (el) => api('group', { id: el.dataset.id, title: el.value }),
  'group-year': (el) => api('group', { id: el.dataset.id, year: el.value }),
  'group-season': (el) => api('group', { id: el.dataset.id, season: el.value }),
  subtitle: (el) => api('item', { id: el.dataset.id, subtitle: el.value }),
  option: (el) => api('options', { [el.dataset.id]: el.value }),
  setting: (el) => api('settings', { [el.dataset.id]: el.value }),
};

document.addEventListener('click', (event) => {
  const el = event.target.closest('[data-action]');
  if (el && !el.disabled && ACTIONS[el.dataset.action]) ACTIONS[el.dataset.action](el);
});
document.addEventListener('change', (event) => {
  const el = event.target.closest('[data-change]');
  if (el && CHANGES[el.dataset.change]) CHANGES[el.dataset.change](el);
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && S.modal) { S.modal = null; render(); }
  if (event.key === 'Enter' && event.target.tagName === 'INPUT') {
    if (event.target.id === 'path-input') ACTIONS['add-path']();
    else if (event.target.closest('.modal')) { const main = document.querySelector('.modal .btn.primary'); if (main) main.click(); }
    else event.target.blur();
  }
});

// Dropped files: the program itself receives their paths (a web page is not told where a file lives);
// here the page only shows where to drop and then moves to the list.
window.addEventListener('dragenter', (event) => { event.preventDefault(); S.dragging += 1; render(); });
window.addEventListener('dragleave', (event) => { event.preventDefault(); S.dragging = Math.max(0, S.dragging - 1); render(); });
window.addEventListener('dragover', (event) => event.preventDefault());
window.addEventListener('drop', async (event) => {
  event.preventDefault();
  S.dragging = 0;
  const zone = event.target.closest ? event.target.closest('[data-drop]') : null;
  const target = zone ? zone.dataset.drop : 'add';
  if (target === 'add') S.view = 'add';
  render();
  if (S.data && !S.data.dialogs) { toast(t('path_hint')); return; }
  const answer = await api('dropped', { target });
  if (target === 'add') added(answer);
  else if (!answer.result || !answer.result.image) toast(t('image_bad'));
});

// start once every script of the page is loaded (library.js comes after this one)
document.addEventListener('DOMContentLoaded', loop);
