// The TV: its card on the Home screen, the "connect the TV" assistant, the connection check and the guide
// for TVs that do not let the computer open the app.
'use strict';

Object.assign(S, { wiz: null, ecp: '' });

const KEYS = {
  home: ICONS.home,
  up: '<svg viewBox="0 0 24 24"><path d="M12 6l7 11H5z"/></svg>',
  left: '<svg viewBox="0 0 24 24"><path d="M6 12l11-7v14z"/></svg>',
  right: '<svg viewBox="0 0 24 24"><path d="M18 12L7 5v14z"/></svg>',
};
// the sequence on the remote that opens Roku's developer screen
const DEVELOPER_KEYS = [['home', 3], ['up', 2], ['right', 1], ['left', 1], ['right', 1], ['left', 1], ['right', 1]];
const LEVELS = {
  ok: ICONS.check, bad: ICONS.close,
  warn: '<svg viewBox="0 0 24 24"><path d="M12 7v7" stroke-width="2.6" stroke-linecap="round" fill="none" stroke="currentColor"/><circle cx="12" cy="18" r="1.5"/></svg>',
  info: '<svg viewBox="0 0 24 24"><path d="M12 11v7" stroke-width="2.6" stroke-linecap="round" fill="none" stroke="currentColor"/><circle cx="12" cy="6.5" r="1.5"/></svg>',
};

// ---------------------------------------------------------------- the card on the Home screen
function tvHtml(d) {
  const tv = d.tv || { state: 'none' };
  const help = `<button class="link" data-action="diag-open">${t('tv_help')}</button>`;
  const code = d.tv_message && d.tv_message.code;
  const more = code === 'ecp_restricted' ? ` <button class="link" data-action="ecp-open">${t('ecp_how')}</button>`
    : code === 'wrong_password' ? ` <button class="link" data-action="tv-modal" data-step="3">${t('tv_give_password')}</button>` : '';
  const message = code ? `<p class="fine message ${code}">${esc(t('tv_msg_' + code))}${more}</p>` : '';
  if (tv.state === 'none') {
    return `<p class="big">${t('tv_none')}</p><p class="fine">${t('tv_none_hint')}</p>
      <div class="row"><button class="btn primary" data-action="tv-modal">${t('tv_connect')}</button>${help}</div>`;
  }
  if (tv.state === 'checking') return `<p class="big">${t('tv_checking')}</p>`;
  if (tv.state === 'unreachable') {
    return `<p class="big warn">${esc(t('tv_unreachable', { ip: tv.ip }))}</p>${message}
      <div class="row"><button class="btn" data-action="tv-test">${t('tv_test')}</button>
        <button class="btn" data-action="tv-modal" data-step="2">${t('tv_change')}</button>${help}</div>`;
  }
  const name = tv.name || t('tv_unnamed');
  const lines = [];
  if (tv.open) lines.push(t('tv_app_open'));
  else if (tv.app === true) lines.push(t('tv_app_yes', { version: tv.app_version }));
  else lines.push(t(tv.app === false ? 'tv_app_no' : 'tv_app_unknown'));
  if (tv.developer === false) lines.push(t('tv_no_developer'));
  if (tv.password_ok === false) lines.push(t('tv_password_bad'));
  const update = tv.update ? `<p class="alert" id="tv-update">${esc(t('tv_update_ready', { version: tv.bundled }))}</p>` : '';
  const open = `<button class="btn${tv.update ? '' : ' primary'}" data-action="tv-open">${t('tv_open')}</button>`;
  const install = (label, main) => `<button class="btn${main ? ' primary' : ''}" data-action="tv-install">${t(label)}</button>`;
  let buttons;
  if (tv.update) buttons = install('tv_update_now', true) + open;
  else if (tv.app === false) buttons = install('tv_install', true);
  // some TVs will not say which apps they have, but an app on screen is surely installed
  else buttons = open + install(tv.app === true || tv.open ? 'tv_update' : 'tv_install', false);
  return `<p class="big">${esc(t(tv.power === 'PowerOn' ? 'tv_on' : 'tv_standby', { name }))}</p>
    <p class="fine">${lines.map(esc).join('<br>')}</p>${update}${message}
    <div class="row">${buttons}<button class="btn" data-action="tv-modal" data-step="2">${t('tv_change')}</button>${help}</div>`;
}

// ---------------------------------------------------------------- the assistant
function wizardHtml(d) {
  const w = S.wiz, tv = d.tv || {};
  const cancel = `<button class="btn" data-action="modal-close">${t('cancel')}</button>`;
  const back = (step) => `<button class="btn" data-action="wiz-go" data-step="${step}">${t('wiz_back')}</button>`;
  const head = `<ol class="wiz-steps">${['prepare', 'find', 'password', 'install'].map((name, i) =>
    `<li class="${w.step === i + 1 ? 'current' : w.step > i + 1 ? 'done' : ''}"><span>${i + 1}</span>${t('wiz_step_' + name)}</li>`).join('')}</ol>`;
  let body, foot;

  if (w.step === 1) {
    const keys = DEVELOPER_KEYS.map(([key, times]) => `<span class="key">${KEYS[key]}${times > 1 ? `<b>×${times}</b>` : ''}</span>`).join('');
    body = `<p>${t('wiz_prepare_intro')}</p>
      <div class="keys" aria-label="${t('wiz_prepare_keys')}">${keys}</div>
      <div class="two"><ol class="steps"><li>${t('wiz_prepare_1')}</li><li>${t('wiz_prepare_2')}</li><li>${t('wiz_prepare_3')}</li><li>${t('wiz_prepare_4')}</li></ol>
        <div class="tv-mock" aria-hidden="true"><strong>Developer Settings</strong><span class="sel">Enable installer and restart</span><span>Cancel</span></div></div>
      <p class="fine">${t('wiz_prepare_note')}</p>`;
    foot = `${cancel}<span class="grow"></span><button class="btn primary" data-action="wiz-go" data-step="2">${t('wiz_prepare_done')}</button>`;
  } else if (w.step === 2) {
    const scan = d.tv_scan || { state: 'idle', found: [] };
    let list;
    if (scan.found.length) {
      list = `<div class="found">${scan.found.map((f) => `<button class="found-tv" data-action="wiz-pick" data-ip="${esc(f.ip)}" data-developer="${f.developer ? 1 : 0}">
        <strong>${esc(f.name || t('tv_unnamed'))}</strong><span class="fine">${esc(f.model)} · ${esc(f.ip)}${tv.ip === f.ip ? ' · ' + t('wiz_find_current') : ''}</span>
        <span class="${f.developer ? 'good' : 'warn'}">${t(f.developer ? 'wiz_find_dev_on' : 'wiz_find_dev_off')}</span><span class="pick">${t('wiz_find_pick')}</span></button>`).join('')}</div>`;
    } else if (scan.state === 'done') list = `<p class="alert" id="wiz-none">${t('wiz_find_none')}</p>`;
    else list = `<p class="fine searching">${t('wiz_find_searching')}</p>`;
    const nodev = w.nodev ? `<p class="alert" id="wiz-nodev">${t('wiz_find_needs_dev')} <button class="link" data-action="wiz-go" data-step="1">${t('wiz_find_back')}</button></p>` : '';
    const manual = w.manual
      ? `<div class="row manual"><label class="grow">${t('wiz_find_ip')}<input id="tv-ip" inputmode="decimal" autocomplete="off" placeholder="192.168.0.50" data-keep="1"></label>
          <button class="btn primary" data-action="wiz-manual-use">${t('wiz_find_use')}</button></div><p class="fine">${t('wiz_find_ip_hint')}</p>`
      : `<p><button class="link" data-action="wiz-manual">${t('wiz_find_manual')}</button></p>`;
    const forget = tv.state && tv.state !== 'none' ? `<button class="btn danger" data-action="tv-forget">${t('tv_forget')}</button>` : '';
    body = `<p>${t('wiz_find_intro')}</p>${list}${nodev}${manual}`;
    foot = `${forget}<span class="grow"></span>${back(1)}<button class="btn" data-action="wiz-scan"${scan.state === 'scanning' ? ' disabled' : ''}>${t(scan.state === 'scanning' ? 'wiz_find_wait' : 'wiz_find_again')}</button>`;
  } else if (w.step === 3) {
    const states = { testing: ['fine', 'wiz_password_testing'], bad: ['alert', 'wiz_password_bad'], unreachable: ['alert', 'wiz_password_unreachable'] };
    const status = states[w.password] ? `<p class="${states[w.password][0]}" id="wiz-status">${t(states[w.password][1])}</p>` : '';
    const saved = tv.has_password ? `<p class="fine">${t('wiz_password_saved')} <button class="link" data-action="wiz-password" data-saved="1">${t('wiz_password_use_saved')}</button></p>` : '';
    body = `<p>${esc(t('wiz_password_intro', { name: tv.name || tv.ip || t('tv_unnamed') }))}</p>
      <label>${t('wiz_password_field')}<input id="tv-password" type="${w.show ? 'text' : 'password'}" autocomplete="off" spellcheck="false" data-keep="1"></label>
      <label class="check"><input type="checkbox" data-change="wiz-show"${w.show ? ' checked' : ''}>${t('wiz_password_show')}</label>
      ${status}${saved}`;
    foot = `${cancel}<span class="grow"></span>${back(2)}<button class="btn primary" data-action="wiz-password"${w.password === 'testing' ? ' disabled' : ''}>${t('wiz_password_test')}</button>`;
  } else {
    const code = w.installing && d.tv_message ? d.tv_message.code : '';
    if (code === 'installed') w.done = true;       // the news goes away after a while; this screen stays
    if (w.done) {
      body = `<div class="done-box" id="wiz-done">${ICONS.check}<div><strong>${t('wiz_install_done')}</strong><p>${t('wiz_install_next')}</p></div></div>`;
      foot = `<span class="grow"></span><button class="btn primary" data-action="modal-close">${t('wiz_finish')}</button>`;
    } else if (code === 'installing') {
      body = `<p class="fine searching">${t('tv_msg_installing')}</p>`;
      foot = `<span class="grow"></span><button class="btn primary" disabled>${t('tv_install')}</button>`;
    } else {
      const other = tv.other_app ? `<p class="alert" id="wiz-other">${esc(t('wiz_install_other', { name: tv.other_app }))}</p>` : '';
      const failed = code === 'wrong_password' ? `<p class="alert" id="wiz-failed">${t('tv_msg_wrong_password')} <button class="link" data-action="wiz-go" data-step="3">${t('tv_give_password')}</button></p>`
        : code === 'install_failed' ? `<p class="alert" id="wiz-failed">${t('wiz_install_failed')}</p>` : '';
      body = `<p>${t('wiz_install_intro')}</p>${other}${failed}`;
      foot = `${cancel}<span class="grow"></span>${back(3)}<button class="btn primary" data-action="wiz-install">${t(failed ? 'wiz_install_retry' : 'tv_install')}</button>`;
    }
  }
  return `<div class="veil" data-action="modal-close"></div><div class="modal wide wizard step-${w.step}" role="dialog" aria-modal="true">
    <h2>${t('wiz_title')}</h2>${head}<div class="modal-body">${body}</div><div class="row end">${foot}</div></div>`;
}

// ---------------------------------------------------------------- "it is not working"
function fixHtml(f) {
  const button = (action, label, extra) => `<button class="btn small" data-action="${action}"${extra || ''}>${t(label)}</button>`;
  if (f.code === 'power_off') return `<div class="row">${button('diag-power', 'power_turn_on')}</div>`;
  if (f.code.startsWith('firewall_') && f.level === 'bad') {
    return `<p class="fine">${t(f.public ? 'diag_fix_firewall_public' : 'diag_fix_firewall')}</p>
      <div class="row">${f.public ? button('system', 'diag_open_network', ' data-name="network"') : button('system', 'diag_open_firewall', ' data-name="firewall"')}</div>`;
  }
  if (f.code === 'tv_none') return `<div class="row">${button('tv-modal', 'tv_connect')}</div>`;
  if (f.code === 'tv_no_developer') return `<div class="row">${button('tv-modal', 'diag_see_how', ' data-step="1"')}</div>`;
  if (f.code === 'tv_unreachable' || f.code === 'tv_other_network') return `<div class="row">${button('tv-modal', 'diag_find_again', ' data-step="2"')}</div>`;
  if (f.code === 'ecp_limited') return `<div class="row">${button('ecp-open', 'ecp_how')}</div>`;
  return '';
}

function diagHtml(d) {
  const g = d.diagnosis || { state: 'idle', findings: [] };
  const running = g.state !== 'done';
  const problems = g.findings.filter((f) => f.level === 'bad' || f.level === 'warn').length;
  const summary = running ? `<p class="fine searching">${t('diag_running')}</p>`
    : `<p class="${problems ? 'warn' : 'good'}" id="diag-summary"><strong>${esc(t(problems ? 'diag_summary_bad' : 'diag_summary_ok', { count: problems }))}</strong></p>`;
  const rows = running && !g.findings.length ? '' : `<ul class="findings modal-body">${g.findings.map((f) =>
    `<li class="finding ${f.level}" id="finding-${f.code}">${LEVELS[f.level] || LEVELS.info}<div><p>${esc(t('diag_' + f.code, f))}</p>${fixHtml(f)}</div></li>`).join('')}</ul>`;
  return `<div class="veil" data-action="modal-close"></div><div class="modal wide diag" role="dialog" aria-modal="true">
    <h2>${t('diag_title')}</h2><p class="fine">${t('diag_intro')}</p>${summary}${rows}
    <div class="row end"><button class="link" data-action="report">${t('report_copy')}</button><span class="grow"></span><button class="btn" data-action="diag-run"${running ? ' disabled' : ''}>${t('diag_again')}</button>
      <button class="btn primary" data-action="modal-close">${t('close')}</button></div></div>`;
}

function ecpHtml(d) {
  const tv = d.tv || {};
  const free = tv.state === 'ok' && !['limited', 'disabled'].includes(tv.ecp);
  const status = S.ecp === 'checking' ? `<p class="fine searching">${t('ecp_checking')}</p>`
    : S.ecp === 'checked' ? `<p class="${free ? 'good' : 'alert'}" id="ecp-status">${t(free ? 'ecp_free' : 'ecp_still')}</p>` : '';
  return `<div class="veil" data-action="modal-close"></div><div class="modal wide" role="dialog" aria-modal="true">
    <h2>${t('ecp_title')}</h2><p>${t('ecp_intro')}</p>
    <ol class="steps"><li>${t('ecp_step1')}</li><li>${t('ecp_step2')}</li><li>${t('ecp_step3')}</li></ol>
    <p class="fine">${t('ecp_note')}</p>${status}
    <div class="row end"><span class="grow"></span><button class="btn" data-action="modal-close">${t('close')}</button>
      <button class="btn primary" data-action="ecp-test"${S.ecp === 'checking' ? ' disabled' : ''}>${t('ecp_test')}</button></div></div>`;
}

function tvModalHtml(d) {
  if (S.modal === 'tv' && S.wiz) return wizardHtml(d);
  if (S.modal === 'diag') return diagHtml(d);
  if (S.modal === 'ecp') return ecpHtml(d);
  return '';
}

// ---------------------------------------------------------------- what the user does
function openWizard(step) {
  const tv = (S.data && S.data.tv) || {};
  S.wiz = { step: step || (tv.state && tv.state !== 'none' ? 2 : 1), manual: false, nodev: false, show: false, password: '', installing: false, done: false };
  S.modal = 'tv';
  if (S.wiz.step === 2) api('tv_scan');
  render();
}

Object.assign(ACTIONS, {
  'tv-modal': (el) => openWizard(Number(el.dataset.step) || 0),
  'tv-forget': () => { S.modal = null; api('tv_save', { ip: '' }); },
  'tv-test': () => api('tv_test'),
  'tv-install': () => api('tv_install'),
  'tv-open': () => api('tv_open'),
  'wiz-go': (el) => {
    const step = Number(el.dataset.step);
    Object.assign(S.wiz, { step, nodev: false, password: '', installing: false, done: false });
    if (step === 2) api('tv_scan');
    render();
  },
  'wiz-scan': () => api('tv_scan'),
  'wiz-manual': () => { S.wiz.manual = true; render(); const field = document.getElementById('tv-ip'); if (field) field.focus(); },
  'wiz-manual-use': async () => {
    const ip = document.getElementById('tv-ip').value.trim().replace(/^https?:\/\//, '').replace(/\/.*$/, '');
    if (!ip) return;
    await api('tv_save', { ip });
    Object.assign(S.wiz, { step: 3, nodev: false, password: '' });
    render();
  },
  'wiz-pick': async (el) => {
    await api('tv_save', { ip: el.dataset.ip });
    if (el.dataset.developer === '1') Object.assign(S.wiz, { step: 3, nodev: false, password: '' });
    else S.wiz.nodev = true;                   // nothing can be installed on it yet
    render();
  },
  'wiz-password': async (el) => {
    const field = document.getElementById('tv-password');
    const password = el.dataset.saved ? '' : field.value;
    if (!password && !el.dataset.saved) { field.focus(); return; }
    S.wiz.password = 'testing';
    render();
    const answer = await api('tv_password', { password });
    const accepted = answer.result ? answer.result.accepted : null;
    S.wiz.password = accepted === true ? '' : accepted === false ? 'bad' : 'unreachable';
    if (accepted === true) S.wiz.step = 4;
    render();
  },
  'wiz-install': async () => {
    await api('tv_install');
    await refresh();                            // the news on screen is this installation's, not an older one's
    S.wiz.installing = true;
    render();
  },
  'diag-open': () => { S.modal = 'diag'; api('diagnose'); },
  'diag-run': () => api('diagnose'),
  'diag-power': async () => { await api('power', { on: true }); api('diagnose'); },
  system: (el) => api('system', { name: el.dataset.name }),
  'ecp-open': () => { S.modal = 'ecp'; S.ecp = ''; render(); },
  'ecp-test': async () => {
    S.ecp = 'checking';
    render();
    await api('tv_test');
    setTimeout(() => { S.ecp = 'checked'; refresh(); }, 4000);     // the TV takes a moment to answer everything
  },
});

Object.assign(CHANGES, {
  'wiz-show': (el) => { S.wiz.show = el.checked; render(); },
});
