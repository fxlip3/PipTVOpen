// The Library screen: the titles as posters, the editor of one title, and the windows it opens
// (choose a frame of the video, search TMDB, the TMDB key, confirm removing).
'use strict';

Object.assign(S, { lib: null, title: null, titleId: null, libRev: null, frame: null, search: null, key: null, confirm: null, pic: null });

// TMDB's terms: their logo next to the notice, and less prominent than PipTV's own
function tmdbNotice() {
  return `<p class="fine notice tmdb-notice"><img src="/tmdb.svg" alt="TMDB" width="64" height="8">${t('tmdb_notice')}</p>`;
}

async function getJson(route) {
  try {
    const answer = await fetch(route, { headers: { 'X-PipTV-Token': TOKEN } });
    return answer.ok ? await answer.json() : null;
  } catch (error) {
    return null;
  }
}

async function loadLibrary() {
  S.lib = await getJson('/api/library');
  if (S.view === 'title' && S.titleId) {
    S.title = await getJson('/api/title/' + S.titleId);
    if (!S.title || S.title.gone) { S.view = 'library'; S.titleId = null; S.title = null; }
  }
  render();
}

function onState() {                       // called every time the program reports its state
  const revision = S.data.library.revision;
  if (revision === S.libRev) return;
  S.libRev = revision;
  if (S.view === 'library' || S.view === 'title') loadLibrary();
}

const fmtClock = (seconds) => {
  const s = Math.max(0, Math.round(seconds));
  const pad = (n) => String(n).padStart(2, '0');
  return (s >= 3600 ? Math.floor(s / 3600) + ':' + pad(Math.floor(s / 60) % 60) : Math.floor(s / 60)) + ':' + pad(s % 60);
};

// ---------------------------------------------------------------- posters and overviews: the three ways
function coversHtml(d, first) {
  const s = d.settings;
  const way = (choice, extra) => `<button class="way${s.covers === choice ? ' current' : ''}" data-action="covers" data-choice="${choice}">
    <strong>${t('covers_' + choice)}${s.covers === choice ? `<span class="pill">${t('covers_current')}</span>` : ''}</strong>
    <span>${t('covers_' + choice + '_text')}</span>${extra || ''}</button>`;
  const key = `<span class="fine">${t(s.tmdb.has_key ? 'covers_key_saved' : 'covers_key_needed')}</span>`;
  const change = s.tmdb.has_key ? ` <button class="link" data-action="key-modal">${t('covers_key_change')}</button>` : '';
  const notice = s.covers === 'tmdb' || s.tmdb.has_key ? `${tmdbNotice()}` : '';
  const heading = first ? `<p class="big">${t('covers_question')}</p>` : `<h3>${t('covers_title')}</h3>`;
  return `<section class="card covers" id="covers">${heading}
    <div class="ways">${way('tmdb', key)}${way('manual')}${way('generic')}</div>
    <p class="fine">${t(first ? 'covers_hint' : 'covers_hint_settings')}${change}</p>${notice}</section>`;
}

// ---------------------------------------------------------------- the titles
function libraryHtml(d) {
  const fetching = d.library.fetching ? `<span class="fine">${t('lib_fetching')}</span>` : '';
  const head = `<header class="page-head"><h1>${t('lib_title')}</h1>${fetching}</header>`;
  const welcome = d.settings.covers ? '' : coversHtml(d, true);
  if (!S.lib) return head + welcome + `<p class="fine">${t('lib_loading')}</p>`;
  if (!S.lib.titles.length) {
    return head + welcome + `<section class="dropzone"><h2>${t('lib_empty')}</h2><p>${t('lib_empty_hint')}</p>
      <div class="row center"><button class="btn primary" data-action="view" data-view="add">${t('library_add')}</button></div></section>`;
  }
  const tiles = S.lib.titles.map((x) => {
    const about = [x.year, x.kind === 'movie' ? t('kind_movie') : t('lib_videos', { count: x.videos })].filter(Boolean).join(' · ');
    const done = x.videos ? x.watched / x.videos : 0;
    return `<button class="tile" id="tile-${x.id}" data-action="title" data-id="${x.id}">
      <span class="tile-img"><img src="/${x.poster}" alt="" loading="lazy">${done ? `<span class="bar"><i style="width:${(done * 100).toFixed(0)}%"></i></span>` : ''}</span>
      <strong>${esc(x.name)}</strong><span class="fine">${esc(about)}</span></button>`;
  }).join('');
  return head + welcome + `<div class="tiles">${tiles}</div>`;
}

// ---------------------------------------------------------------- one title
function pictureLinks(id, which, custom, episode) {
  const extra = episode ? ` data-episode="${episode}"` : '';
  return `<button class="link" data-action="pic-choose" data-id="${id}" data-which="${which}">${t('ed_pic_choose')}</button>
    <button class="link" data-action="frame" data-id="${id}" data-which="${which}"${extra}>${t('ed_pic_frame')}</button>
    ${custom ? `<button class="link" data-action="pic-auto" data-id="${id}" data-which="${which}">${t('ed_pic_auto')}</button>` : ''}`;
}

function tmdbHtml(d, x) {
  const tm = x.tmdb;
  if (tm.state === 'off') {
    return `<p class="fine">${t('ed_tmdb_off')} <button class="link" data-action="tmdb-match" data-match="null">${t('ed_tmdb_use')}</button></p>`;
  }
  if (!d.settings.tmdb.enabled) return `<p class="fine">${t('ed_tmdb_disabled')}</p>`;
  const stop = `<button class="link" data-action="tmdb-match" data-match="false">${t('ed_tmdb_stop')}</button>`;
  if (tm.state === 'matched') {
    return `<p class="fine${tm.auto ? ' warn' : ''}">${t(tm.auto ? 'ed_tmdb_auto' : 'ed_tmdb_matched')}
      <button class="link" data-action="tmdb-search">${t('ed_tmdb_wrong')}</button> ${stop}</p>`;
  }
  return `<p class="fine">${t('ed_tmdb_none')} <button class="link" data-action="tmdb-search">${t('ed_tmdb_search')}</button> ${stop}</p>`;
}

function episodeHtml(x, e, movie) {
  const off = x.editable ? '' : ' disabled';
  const texts = movie ? `<div class="ep-text"><span class="fine path" title="${esc(e.file)}">${esc(e.file)}</span></div>` : `<div class="ep-text">
      <input data-change="edit" data-id="${e.id}" data-field="title" placeholder="${t('ed_ep_title')}" value="${esc(e.title)}"${off}>
      <input class="quiet" data-change="edit" data-id="${e.id}" data-field="overview" placeholder="${t('ed_ep_overview')}" value="${esc(e.overview)}"${off}></div>`;
  return `<div class="ep" id="ep-${e.id}">
    <button class="thumb" title="${t('ed_thumb')}" data-action="frame" data-id="${e.id}" data-which="thumb" data-episode="${e.id}" data-custom="${e.custom_thumb ? 1 : 0}" data-drop="image:${e.id}:thumb"><img src="/${e.thumb}" alt="" loading="lazy"></button>
    ${movie ? '' : `<span class="num">${t('ed_ep', { n: e.number })}</span>`}${texts}
    <span class="fine">${fmtDuration(e.duration)}</span>
    <label class="check"><input type="checkbox" data-change="watched" data-id="${e.id}"${e.progress >= 1 ? ' checked' : ''}>${t('ed_watched')}</label>
    <button class="icon" title="${t('ed_remove_ep')}" aria-label="${t('ed_remove_ep')}" data-action="ask-delete" data-id="${e.id}" data-name="${esc(e.file)}">${ICONS.close}</button></div>`;
}

function seasonHtml(x, s) {
  const movie = x.kind === 'movie' && x.seasons.length === 1 && s.episodes.length === 1;
  const all = s.episodes.every((e) => e.progress >= 1);
  const head = s.own ? `<div class="group-head">
      <div class="pic small" data-drop="image:${s.id}:poster"><img src="/${s.poster}" alt=""></div>
      <label class="grow">${t('ed_season_name')}<input data-change="edit" data-id="${s.id}" data-field="name" value="${esc(s.name)}"></label>
      <label>${t('ed_year')}<input class="short" inputmode="numeric" maxlength="4" data-change="edit" data-id="${s.id}" data-field="year" value="${esc(s.year == null ? '' : s.year)}"></label>
      <button class="btn small" title="${t('ed_up')}" aria-label="${t('ed_up')}" data-action="move" data-id="${s.id}" data-direction="-1">↑</button>
      <button class="btn small" title="${t('ed_down')}" aria-label="${t('ed_down')}" data-action="move" data-id="${s.id}" data-direction="1">↓</button></div>
    <input class="quiet" data-change="edit" data-id="${s.id}" data-field="overview" placeholder="${t('ed_overview_ph')}" value="${esc(s.overview)}">` : `<h3>${t('ed_videos')}</h3>`;
  const tools = movie ? '' : `<div class="row tools">
      <button class="link" data-action="watched" data-id="${s.id}" data-value="${all ? 0 : 1}">${t(all ? 'ed_none_watched' : 'ed_all_watched')}</button>
      ${s.own ? `<span class="fine">${t('ed_poster')}:</span> ${pictureLinks(s.id, 'poster', s.custom_poster, s.episodes[0].id)}
        <span class="grow"></span><button class="link bad" data-action="ask-delete" data-id="${s.id}" data-name="${esc(s.name)}">${t('ed_remove_season')}</button>` : ''}</div>`;
  return `<section class="group season" id="season-${s.id}">${head}${tools}
    <div class="eps">${s.episodes.map((e) => episodeHtml(x, e, movie)).join('')}</div></section>`;
}

function titleHtml(d) {
  const x = S.title;
  const back = `<button class="link back" data-action="view" data-view="library">‹ ${t('lib_back')}</button>`;
  if (!x) return `<header class="page-head">${back}</header><p class="fine">${t('lib_loading')}</p>`;
  const off = x.editable ? '' : ' disabled';
  const kinds = [['series', t('kind_series')], ['movie', t('kind_movie')]];
  const pictures = x.editable ? `<div class="pic-links">${pictureLinks(x.id, 'poster', x.custom_poster)}</div>` : '';
  const fanart = x.editable ? `<section class="card fanart" id="fanart" data-drop="image:${x.id}:fanart"><h3>${t('ed_fanart')}</h3>
      <img src="/${x.backdrop}" alt=""><div class="row">${pictureLinks(x.id, 'fanart', x.custom_backdrop)}<span class="fine">${t('ed_pic_drop')}</span></div></section>` : '';
  return `<header class="page-head">${back}<div class="row">
      <button class="btn" data-action="open" data-path="${esc(x.folder)}">${t('library_open')}</button>
      <button class="btn danger" data-action="ask-delete" data-id="${x.id}" data-name="${esc(x.name)}">${t('ed_remove')}</button></div></header>
    ${x.editable ? '' : `<p class="alert">${t('ed_loose')}</p>`}
    <section class="title-top">
      <div class="pic" id="poster" data-drop="image:${x.id}:poster"><img src="/${x.poster}" alt="">${pictures}</div>
      <div class="title-form">
        <div class="group-head">
          <label class="grow">${t('ed_name')}<input class="name" data-change="edit" data-id="${x.id}" data-field="name" value="${esc(x.name)}"${off}></label>
          <label>${t('ed_kind')}${select('edit-kind', x.id, x.kind, kinds, !x.editable)}</label>
          <label>${t('ed_year')}<input class="short" inputmode="numeric" maxlength="4" data-change="edit" data-id="${x.id}" data-field="year" value="${esc(x.year == null ? '' : x.year)}"${off}></label>
        </div>
        <label>${t('ed_genres')}<input data-change="edit" data-id="${x.id}" data-field="genres" value="${esc(x.genres)}"${off}></label>
        <label>${t('ed_overview')}<textarea rows="4" data-change="edit" data-id="${x.id}" data-field="overview" placeholder="${t('ed_overview_ph')}"${off}>${esc(x.overview)}</textarea></label>
        ${x.editable ? tmdbHtml(d, x) : ''}
      </div>
    </section>
    ${fanart}${x.seasons.map((s) => seasonHtml(x, s)).join('')}`;
}

// ---------------------------------------------------------------- "is it this one?" in the Add screen
function matchHtml(group, editable) {
  const m = group.match || { state: 'off' };
  if (m.state === 'searching') return `<p class="fine match-line">${t('match_searching')}</p>`;
  if (m.state === 'none') return `<p class="fine match-line">${t('match_none')}</p>`;
  if (m.state !== 'found') {
    return m.no_tmdb && editable && group.kind !== 'other'
      ? `<p class="fine match-line">${t('match_off')} <button class="link" data-action="match-on" data-id="${group.id}">${t('match_on')}</button></p>` : '';
  }
  const pick = m.pick;
  const name = esc(pick.name) + (pick.year ? ` (${esc(pick.year)})` : '');
  const poster = pick.poster ? `<img src="${esc(pick.poster)}" alt="">` : '';
  const text = `<span><span class="fine">${t(m.confirmed ? 'match_confirmed' : 'match_question')}</span> <strong>${name}</strong></span>`;
  if (!editable) return `<div class="match">${poster}${text}</div>`;
  const others = [['', t('match_other')]].concat((m.others || []).map((o) => [o.id, o.name + (o.year ? ` (${o.year})` : '')]), [['skip', t('match_skip')]]);
  const yes = m.confirmed ? '' : `<button class="btn small" data-action="match-yes" data-id="${group.id}" data-pick="${esc(pick.id)}">${t('match_yes')}</button>`;
  return `<div class="match" id="match-${group.id}">${poster}${text}${yes}${select('match-other', group.id, '', others)}</div>`;
}

// ---------------------------------------------------------------- the windows that open over the page
function libraryModalHtml(d) {
  const veil = '<div class="veil" data-action="modal-close"></div>';
  const cancel = `<button class="btn" data-action="modal-close">${t('cancel')}</button>`;
  if (S.modal === 'key') {
    const state = S.key && S.key.state;
    const status = !state ? '' : `<p class="${state === 'valid' ? 'good' : state === 'testing' ? 'fine' : 'alert'}" id="key-status">${t('key_' + state)}</p>`;
    const forget = d.settings.tmdb.has_key ? `<button class="link bad" data-action="key-forget">${t('key_forget')}</button>` : '';
    return `${veil}<div class="modal" role="dialog" aria-modal="true"><h2>${t('key_title')}</h2>
      <ol class="steps"><li>${t('key_step1')} <button class="link" data-action="link" data-name="tmdb_signup">${t('key_open_signup')}</button></li>
        <li>${t('key_step2')} <button class="link" data-action="link" data-name="tmdb_key">${t('key_open_api')}</button></li>
        <li>${t('key_step3')}</li></ol>
      <label>${t('key_field')}<input id="key-input" autocomplete="off" spellcheck="false" data-keep="1"></label>${status}
      ${tmdbNotice()}
      <div class="row end">${forget}<span class="grow"></span>${cancel}<button class="btn primary" data-action="key-save">${t('key_test')}</button></div></div>`;
  }
  if (S.modal === 'frame' && S.frame) {
    const f = S.frame;
    const chooser = f.which !== 'thumb' && f.episodes.length > 1
      ? `<label>${t('frame_episode')}${select('frame-episode', '', f.episode, f.episodes.map((e) => [e.id, e.label]))}</label>` : '';
    return `${veil}<div class="modal wide" role="dialog" aria-modal="true"><h2>${t('frame_title')}</h2>${chooser}
      <img class="frame" id="frame-img" src="/frame/${f.episode}?t=${Math.round(f.t)}&amp;k=${encodeURIComponent(TOKEN)}" alt="">
      <input type="range" id="frame-range" min="0" max="${Math.max(1, Math.floor(f.duration) - 1)}" value="${Math.round(f.t)}" data-keep="1">
      <p class="fine">${fmtClock(f.t)} · ${t('frame_hint')}</p>
      <div class="row end">${f.custom ? `<button class="link" data-action="pic-auto" data-id="${f.id}" data-which="${f.which}">${t('ed_pic_auto')}</button>` : ''}
        <span class="grow"></span>${cancel}<button class="btn primary" data-action="frame-use">${t('frame_use')}</button></div></div>`;
  }
  if (S.modal === 'search' && S.search) {
    const q = S.search;
    let body = '';
    if (q.state === 'loading') body = `<p class="fine">${t('search_loading')}</p>`;
    else if (q.state) body = `<p class="alert">${t('search_' + q.state)}</p>`;
    else if (q.results && !q.results.length) body = `<p class="fine">${t('search_none')}</p>`;
    else if (q.results) {
      body = `<div class="results">${q.results.map((r, i) => `<button class="result" data-action="search-pick" data-index="${i}">
        ${r.poster ? `<img src="${esc(r.poster)}" alt="">` : '<span class="noimg"></span>'}
        <span><strong>${esc(r.name)}${r.year ? ` (${esc(r.year)})` : ''}</strong>
          <span class="fine">${t(r.kind === 'movie' ? 'kind_movie' : 'kind_series')}${r.original && r.original !== r.name ? ' · ' + esc(r.original) : ''}</span>
          <span class="fine clamp">${esc(r.overview)}</span></span></button>`).join('')}</div>`;
    }
    return `${veil}<div class="modal wide" role="dialog" aria-modal="true"><h2>${t('search_title')}</h2>
      <div class="row"><input id="search-query" class="grow" value="${esc(q.query)}" placeholder="${t('search_field')}" data-keep="1">
        ${select('search-kind', '', q.kind, [['any', t('search_any')], ['movie', t('kind_movie')], ['tv', t('kind_series')]])}
        <button class="btn primary" data-action="search-go">${t('search_go')}</button></div>
      <label class="check"><input type="checkbox" data-change="search-replace"${q.replace ? ' checked' : ''}>${t('search_replace')}</label>
      ${body}${tmdbNotice()}
      <div class="row end"><button class="btn" data-action="modal-close">${t('close')}</button></div></div>`;
  }
  if (S.modal === 'confirm' && S.confirm) {
    return `${veil}<div class="modal" role="dialog" aria-modal="true"><h2>${t('confirm_title')}</h2>
      <p>${esc(t('confirm_text', { name: S.confirm.name }))}</p>
      <div class="row end">${cancel}<button class="btn primary danger-fill" data-action="delete-yes">${t('confirm_yes')}</button></div></div>`;
  }
  if (S.modal === 'pic' && S.pic) {
    return `${veil}<div class="modal" role="dialog" aria-modal="true"><h2>${t('ed_pic_path')}</h2>
      <input id="pic-path" data-keep="1" placeholder="${t('ed_pic_path')}">
      <div class="row end">${cancel}<button class="btn primary" data-action="pic-path-use">${t('ed_pic_use')}</button></div></div>`;
  }
  return '';
}

// ---------------------------------------------------------------- what the user does
function episodesFor(id) {
  const season = S.title.seasons.find((s) => s.id === id);
  const seasons = season ? [season] : S.title.seasons;
  return seasons.flatMap((s) => s.episodes.map((e) => ({
    id: e.id, duration: e.duration,
    label: (S.title.seasons.length > 1 ? s.name + ' · ' : '') + (e.title || t('ed_ep', { n: e.number })),
  })));
}

async function runSearch() {
  const q = S.search;
  const field = document.getElementById('search-query');
  if (field) q.query = field.value.trim();
  if (!q.query) return;
  q.state = 'loading';
  render();
  const answer = await api('tmdb_search', { query: q.query, kind: q.kind });
  const result = answer.result || { error: 'offline', results: [] };
  q.state = result.error || '';
  q.results = result.results;
  render();
}

let frameTimer = null;

Object.assign(ACTIONS, {
  title: (el) => { S.view = 'title'; S.titleId = el.dataset.id; S.title = null; render(); loadLibrary(); document.getElementById('main').scrollTop = 0; },
  covers: (el) => {
    if (el.dataset.choice === 'tmdb' && !S.data.settings.tmdb.has_key) return ACTIONS['key-modal']();
    return api('covers', { choice: el.dataset.choice });
  },
  'key-modal': () => { S.modal = 'key'; S.key = { state: '' }; render(); const field = document.getElementById('key-input'); if (field) field.focus(); },
  'key-save': async () => {
    const key = document.getElementById('key-input').value.trim();
    if (!key) return;
    S.key = { state: 'testing' };
    render();
    const answer = await api('tmdb_save', { key });
    const valid = answer.result ? answer.result.valid : false;
    S.key = { state: valid === true ? 'valid' : valid === false ? 'invalid' : 'offline' };
    render();
    if (valid === true) setTimeout(() => { if (S.modal === 'key') { S.modal = null; render(); } }, 1600);
  },
  'key-forget': () => { S.modal = null; api('tmdb_forget'); },
  link: (el) => api('link', { name: el.dataset.name }),
  move: (el) => api('move', { id: el.dataset.id, direction: Number(el.dataset.direction) }),
  watched: (el) => api('watched', { id: el.dataset.id, value: el.dataset.value === '1' }),
  'ask-delete': (el) => { S.confirm = { id: el.dataset.id, name: el.dataset.name }; S.modal = 'confirm'; render(); },
  'delete-yes': async () => {
    const id = S.confirm.id;
    S.modal = null;
    render();
    const answer = await api('delete', { id });
    if (!answer.ok) { toast(t('remove_failed')); return; }
    if (S.titleId === id) { S.view = 'library'; S.titleId = null; S.title = null; }
    if (S.lib) S.lib.titles = S.lib.titles.filter((x) => x.id !== id);     // not drawn again: its poster is gone too
    loadLibrary();
  },
  'pic-choose': async (el) => {
    if (!S.data.dialogs) { S.pic = { id: el.dataset.id, which: el.dataset.which }; S.modal = 'pic'; render(); return; }
    await api('image_choose', { id: el.dataset.id, which: el.dataset.which });
  },
  'pic-path-use': async () => {
    const path = document.getElementById('pic-path').value.trim().replace(/^"|"$/g, '');
    S.modal = null;
    const answer = await api('image_set', { id: S.pic.id, which: S.pic.which, path });
    if (!answer.ok) toast(t('image_bad'));
  },
  'pic-auto': (el) => { if (S.modal === 'frame') S.modal = null; return api('image_clear', { id: el.dataset.id, which: el.dataset.which }); },
  frame: (el) => {
    const episodes = episodesFor(el.dataset.id);
    const first = episodes.find((e) => e.id === el.dataset.episode) || episodes[0];
    S.frame = { id: el.dataset.id, which: el.dataset.which, episode: first.id, duration: first.duration, t: Math.round(first.duration * 0.3), episodes,
      custom: el.dataset.custom === '1' };            // an episode picture the user chose can go back to the automatic one
    S.modal = 'frame';
    render();
  },
  'frame-use': () => { const f = S.frame; S.modal = null; api('frame_use', { episode: f.episode, t: f.t, id: f.id, which: f.which }); },
  'tmdb-search': () => {
    const x = S.title;
    S.search = { id: x.id, query: x.name, kind: x.kind === 'movie' ? 'movie' : 'tv', results: null, state: '', replace: true };
    S.modal = 'search';
    render();
    runSearch();
  },
  'search-go': () => runSearch(),
  'search-pick': (el) => {
    const pick = S.search.results[Number(el.dataset.index)];
    S.modal = null;
    api('match', { id: S.search.id, match: { kind: pick.kind, id: pick.id }, replace: S.search.replace });
  },
  'tmdb-match': (el) => api('match', { id: S.title.id, match: JSON.parse(el.dataset.match), replace: false }),
  'match-yes': (el) => api('group', { id: el.dataset.id, match: Number(el.dataset.pick) }),
  'match-on': (el) => api('group', { id: el.dataset.id, tmdb: true }),
});

Object.assign(CHANGES, {
  edit: (el) => api('edit', { id: el.dataset.id, [el.dataset.field]: el.value }),
  'edit-kind': (el) => api('edit', { id: el.dataset.id, kind: el.value }),
  watched: (el) => api('watched', { id: el.dataset.id, value: el.checked }),
  'match-other': (el) => {
    if (el.value === 'skip') return api('group', { id: el.dataset.id, tmdb: false });
    return el.value ? api('group', { id: el.dataset.id, match: Number(el.value) }) : null;
  },
  'frame-episode': (el) => {
    const episode = S.frame.episodes.find((e) => e.id === el.value);
    Object.assign(S.frame, { episode: episode.id, duration: episode.duration, t: Math.round(episode.duration * 0.3) });
    const range = document.getElementById('frame-range');
    if (range) range.value = S.frame.t;
    render();
  },
  'search-kind': (el) => { S.search.kind = el.value; runSearch(); },
  'search-replace': (el) => { S.search.replace = el.checked; },
});

// the bar of the frame chooser: show the new moment a little after the user stops dragging
document.addEventListener('input', (event) => {
  if (event.target.id !== 'frame-range' || !S.frame) return;
  S.frame.t = Number(event.target.value);
  clearTimeout(frameTimer);
  frameTimer = setTimeout(render, 180);
});
