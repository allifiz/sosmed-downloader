/* Arus — tampilan. Status dibaca dari Python (api.state) dan dirender ulang per layar. */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

const ICONS = {
  next: ['next-17.svg', 'next', 17], nextW: ['next-17w.svg', 'next', 17], next19: ['next-19.svg', 'next', 19],
  folder: ['folder-17.svg', 'folder', 17], folderW: ['folder-17w.svg', 'folder', 17], folder19: ['folder-19.svg', 'folder', 19],
  link: ['link.svg', 'link', 20], film: ['film-19.svg', 'film', 19], film21: ['film-21.svg', 'film', 21],
  film21Red: ['film-21-red.svg', 'film', 21], downloadW: ['download-w.svg', 'download', 17], left: ['left.svg', 'left', 17],
  plus: ['plus.svg', 'plus', 17], refresh: ['refresh.svg', 'refresh', 17],
};
const ico = (name) => {
  const [file, group, size] = ICONS[name];
  return `<span class="ico i${size}"><img class="g-${group}" src="assets/${file}" alt=""></span>`;
};
const GLYPH = {
  facebook: { 54: 'fb.svg', d: 'fb-sm.svg' },
  pinterest: { 54: 'pin.svg', 45: 'pin-md.svg', d: 'pin-sm.svg' },
  tiktok: { d: 'tt-sm.svg' },
};
const badge = (p, size) => {
  const g = GLYPH[p] || GLYPH.facebook;
  return `<span class="badge ${esc(p)} b${size}"><img src="assets/${g[size] || g.d}" alt=""></span>`;
};
const CRUMB = { form: 'Unduhan baru', preview: 'Pratinjau', progress: 'Progres unduhan', done: 'Hasil unduhan' };

let api = null;
let S = null;            // snapshot terakhir dari Python
let renderedKey = '';
let form = null;         // isian form lokal (sumber kebenaran saat mengetik)
let checkSeq = 0;
let lastCurrent = '';

/* ------------------------------------------------------------------ util */
function viewKey(s) {
  if (s.view === 'form') return `form:${s.platform}:${s.form.mode}`;
  if (s.view === 'home') return `home:${JSON.stringify(s.recent)}`;
  return s.view;
}

async function call(name, ...args) {
  const res = await api[name](...args);
  if (res && typeof res === 'object' && 'view' in res) apply(res);
  return res;
}

function confirmDialog(title, text, okText = 'Lanjutkan') {
  return new Promise((resolve) => {
    const m = $('#modal');
    $('#modalTitle').textContent = title;
    $('#modalText').textContent = text;
    $('#modalOk').textContent = okText;
    m.classList.add('open');
    const done = (v) => { m.classList.remove('open'); $('#modalOk').onclick = $('#modalCancel').onclick = null; resolve(v); };
    $('#modalOk').onclick = () => done(true);
    $('#modalCancel').onclick = () => done(false);
    $('#modalOk').focus();
  });
}

/* --------------------------------------------------------------- beranda */
function renderHome(s) {
  const cards = s.platforms.map((p) => `
    <div class="pcard" role="button" tabindex="0" data-open="${esc(p.key)}">
      ${badge(p.key, 40)}<span class="arrow">${ico('next19')}</span>
      <b>${esc(p.name)}</b><span class="sub">${esc(p.sub)}</span>
    </div>`).join('');
  const recent = s.recent.length ? s.recent.map((r, i) => `
    <div class="rrow">
      ${badge(r.platform, 45)}
      <div class="txt"><b>${esc(r.source)}</b><span>${esc(r.name)}  ·  ${esc(r.date)}</span></div>
      <div class="count">${esc(r.count)} video</div>
      <button class="btn w155" type="button" data-recent="${i}">Buka folder ${ico('next')}</button>
    </div>`).join('') : '<div class="empty">Belum ada unduhan. Hasil unduhan terakhir akan muncul di sini.</div>';
  return `
    <section class="hero">
      <h1>Unduhan baru</h1>
      <p>Pilih sumber untuk menyimpan video terbaru ke komputermu.</p>
      <img class="art" src="assets/gravure.svg" alt="">
    </section>
    <h2>Pilih platform</h2>
    <div class="cards">${cards}</div>
    <h2>Unduhan terakhir</h2>
    <div class="recent">${recent}</div>`;
}

function bindHome(root) {
  root.querySelectorAll('[data-open]').forEach((b) => {
    b.onclick = () => call('open_form', b.dataset.open);
    b.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); b.click(); } };
  });
  root.querySelectorAll('[data-recent]').forEach((b) => { b.onclick = () => api.open_recent(+b.dataset.recent); });
}

/* ------------------------------------------------------------------ form */
function renderForm(s) {
  const m = s.form_meta;
  const f = s.form;
  const presets = ['10', '25', '50'].map((v) =>
    `<button class="chip${f.limit === v ? ' on' : ''}" type="button" data-limit="${v}">${v}</button>`).join('');
  const modes = m.modes ? `
    <div class="field modes">
      <span class="label">Cari dari</span>
      <div class="chips">
        <button class="chip${f.mode === 'profile' ? ' on' : ''}" type="button" data-mode="profile">Profil</button>
        <button class="chip${f.mode === 'keyword' ? ' on' : ''}" type="button" data-mode="keyword">Kata kunci</button>
      </div>
    </div>` : '';
  return `
    <div class="phead">${badge(s.platform, 54)}<div><h1>${esc(m.name)}</h1><p>${esc(m.sub)}</p></div></div>
    <div class="formgrid">
      <section class="card">
        <h3>Sumber video</h3>
        ${modes}
        <div class="field${m.modes ? ' mt18' : ''}">
          <label class="label" for="link">${esc(m.field)}</label>
          <div class="inputbox" id="linkBox">${f.mode === 'keyword' && m.modes ? '' : ico('link')}
            <input id="link" type="text" spellcheck="false" autocomplete="off" placeholder="${esc(m.placeholder)}" value="${esc(f.link)}">
          </div>
          <div class="hint" id="linkHint"></div>
        </div>
        <div class="field">
          <span class="label">${esc(m.limit_label)}</span>
          <div class="chips">
            ${presets}
            <button class="chip${f.limit === 'lain' ? ' on' : ''}" type="button" data-limit="lain">Jumlah lain</button>
            <input class="custom" id="custom" type="text" inputmode="numeric" maxlength="5" value="${esc(f.custom)}"
              ${f.limit === 'lain' ? '' : 'hidden'} aria-label="Jumlah video">
          </div>
          <div class="hint error" id="limitErr" hidden></div>
          <label class="check" title="Batas dihitung dari video yang belum ada di folder tujuan, jadi menjalankan ulang melanjutkan ke video berikutnya.">
            <input type="checkbox" id="onlyNew"${f.only_new ? ' checked' : ''}>
            <b>Hanya video yang belum diunduh</b><span>· jalankan ulang untuk lanjut ke video berikutnya</span>
          </label>
        </div>
        <div class="field">
          <span class="label">Folder tujuan</span>
          <div class="folderbox">${ico('folder19')}<span class="path" id="folderPath"></span>
            <button class="linkbtn" type="button" id="chooseFolder">Ubah</button></div>
        </div>
        <div class="actions">
          <button class="btn primary w188" type="button" id="submit"><span id="submitText">${esc(m.action)}</span>
            <span id="submitIco"></span></button>
          <button class="btn" type="button" id="cancelSearch" hidden>Batal</button>
          <button class="btn" type="button" id="retrySearch" hidden>Coba lagi ${ico('refresh')}</button>
        </div>
        <div class="status" id="status"></div>
      </section>
      <aside class="summary">
        <h3>Ringkasan</h3>
        <img class="art" src="assets/koleksi.svg" alt="">
        <div class="srow"><small>Sumber</small><b id="sumSource">—</b></div>
        <div class="srow"><small>Jumlah</small><b id="sumJumlah">—</b></div>
        <div class="srow"><small>Disimpan di</small><b id="sumFolder" title="">—</b></div>
        <div class="srow account"><small>Akun ${esc(m.name)}</small><b id="accLabel">—</b>
          <div class="msg" id="accMsg"></div>
          <button class="linkbtn" type="button" id="accBtn"></button></div>
      </aside>
    </div>`;
}

function bindForm(root, s) {
  form = { ...s.form };
  const link = $('#link', root);
  const custom = $('#custom', root);
  link.oninput = () => { form.link = link.value; scheduleCheck(); };
  link.onkeydown = (e) => { if (e.key === 'Enter') submit(); };
  custom.oninput = () => { form.custom = custom.value; scheduleCheck(); };
  custom.onkeydown = (e) => { if (e.key === 'Enter') submit(); };
  $('#onlyNew', root).onchange = (e) => { form.only_new = e.target.checked; scheduleCheck(); };
  root.querySelectorAll('[data-limit]').forEach((b) => {
    b.onclick = () => {
      form.limit = b.dataset.limit;
      root.querySelectorAll('[data-limit]').forEach((x) => x.classList.toggle('on', x === b));
      custom.hidden = form.limit !== 'lain';
      if (!custom.hidden) custom.focus();
      scheduleCheck();
    };
  });
  root.querySelectorAll('[data-mode]').forEach((b) => {
    b.onclick = async () => {
      if (form.mode === b.dataset.mode) return;
      form.mode = b.dataset.mode;
      form.link = '';
      await api.check(form);
      renderedKey = '';
      lastVersion = -1;
      await poll();
      $('#link')?.focus();
    };
  });
  $('#chooseFolder', root).onclick = () => call('choose_folder', form.folder);
  $('#submit', root).onclick = submit;
  $('#cancelSearch', root).onclick = () => api.cancel();
  $('#retrySearch', root).onclick = () => call('submit', form);
  applyCheck(s.check);
  updateForm(s);
  if (!form.link) link.focus();
}

function scheduleCheck() {
  const seq = ++checkSeq;
  api.check(form).then((chk) => { if (seq === checkSeq) applyCheck(chk); });
}

function applyCheck(chk) {
  if (!chk) return;
  const box = $('#linkBox');
  const hint = $('#linkHint');
  if (!box) return;
  box.classList.toggle('error', chk.link.state === 'error');
  hint.className = 'hint' + (chk.link.state === 'ok' ? ' ok' : chk.link.state === 'error' ? ' error' : '');
  hint.textContent = chk.link.state === 'ok' ? `${chk.link.kind}  ·  ${chk.link.name}` : chk.link.text;
  const err = $('#limitErr');
  err.hidden = chk.limit.ok;
  err.textContent = chk.limit.error;
  $('#custom').classList.toggle('error', !chk.limit.ok);
  $('#sumSource').textContent = chk.summary.source;
  $('#sumJumlah').textContent = chk.summary.jumlah;
  $('#sumFolder').textContent = chk.summary.folder;
  $('#folderPath').textContent = chk.summary.folder;
  $('#sumFolder').title = $('#folderPath').title = form ? form.folder : '';
  const btn = $('#submit');
  btn.dataset.ready = chk.ready ? '1' : '';
  syncSubmit();
}

function syncSubmit() {
  const btn = $('#submit');
  if (!btn || !S || S.view !== 'form') return;
  // Isian belum siap: tombol putih seperti di desain, tetap bisa diklik untuk menampilkan alasannya.
  const green = btn.dataset.ready === '1' || !!S.searching;
  btn.classList.toggle('primary', green);
  btn.disabled = !!S.searching;
  const tiktok = S.platform === 'tiktok';
  const icon = tiktok ? 'downloadW' : (green ? 'nextW' : 'next');
  const key = `${icon}:${green}`;
  if (btn.dataset.icon !== key) {
    btn.dataset.icon = key;
    $('#submitIco').innerHTML = ico(icon);
    $('#submitIco').classList.toggle('darkicon', tiktok && !green);
  }
  $('#submitText').textContent = S.searching ? 'Mencari…' : S.form_meta.action;
}

function updateForm(s) {
  if (form && s.form.folder !== form.folder) {
    form.folder = s.form.folder;
    applyCheck(s.check);
  }
  const st = $('#status');
  const kind = s.status.kind;
  const stKey = `${kind}|${s.status.text}`;
  if (st.dataset.key !== stKey) {
    st.dataset.key = stKey;
    st.className = 'status' + (kind === 'error' ? ' error' : '');
    st.innerHTML = s.status.text ? `${kind === 'busy' ? '<i class="spin"></i>' : ''}<span>${esc(s.status.text)}</span>` : '';
  }
  $('#cancelSearch').hidden = !s.searching;
  $('#retrySearch').hidden = s.searching || !s.can_retry;
  syncSubmit();
  const a = s.account;
  $('#accLabel').textContent = a.label;
  const msg = $('#accMsg');
  msg.textContent = a.message;
  msg.className = 'msg' + (a.error ? ' error' : '');
  const btn = $('#accBtn');
  btn.textContent = a.logging_in ? 'Batalkan login' : a.linked ? 'Putuskan akun' : 'Tautkan akun';
  btn.onclick = async () => {
    const name = s.form_meta.name;
    if (a.logging_in) return call('cancel_login');
    if (a.linked) {
      if (await confirmDialog(`Putuskan akun ${name}`, `Hapus sesi login ${name} dari aplikasi ini?`, 'Putuskan')) {
        call('disconnect', s.platform);
      }
      return;
    }
    if (await confirmDialog(`Tautkan akun ${name}`, a.warning)) call('link', s.platform);
  };
}

function submit() {
  if (!S || S.searching) return;
  call('submit', form);
}

/* ------------------------------------------------------------- pratinjau */
function head(s, title) {
  const r = s.result;
  return `<div class="phead">${badge(s.platform, 54)}<div><h1>${esc(title)}</h1>
    <p>${esc(r.platform_name)}  /  ${esc(s.view === 'preview' ? 'Pratinjau video' : r.source)}</p></div></div>`;
}

function renderPreview(s) {
  const r = s.result;
  const rows = r.items.map((it) => `
    <div class="vrow">${ico('film')}<div class="t" title="${esc(it.title)}">${esc(it.title)}</div>
      <div class="d">${esc(it.date)}</div><div class="x" title="ID ${esc(it.id)}">${esc(it.id)}</div></div>`).join('');
  const note = r.empty ? `<p class="note error">${esc(r.empty)}</p>` : (r.note ? `<p class="note">${esc(r.note)}</p>` : '');
  return `
    ${head(s, r.source)}
    <div class="band"><b>${esc(r.found)}</b><span>${esc(r.order)}</span></div>
    ${note}
    <div class="list">${rows}</div>
    <div class="footer">
      <button class="btn" type="button" id="back">Kembali ${ico('left')}</button>
      ${r.retryable ? `<button class="btn" type="button" id="retry">Coba lagi ${ico('refresh')}</button>` : ''}
      <div class="spacer"></div>
      ${r.n ? `<button class="btn primary w209" type="button" id="download">Unduh ${r.n} video ${ico('downloadW')}</button>` : ''}
    </div>`;
}

function bindPreview(root) {
  $('#back', root).onclick = () => call('back');
  const retry = $('#retry', root);
  if (retry) retry.onclick = () => call('retry_search');
  const dl = $('#download', root);
  if (dl) dl.onclick = () => call('download');
}

/* ---------------------------------------------------------- progres/hasil */
function renderTransfer(s) {
  const done = s.view === 'done';
  const title = done ? (s.download.cancelled ? 'Unduhan dihentikan' : 'Unduhan selesai') : 'Sedang mengunduh';
  return `
    ${head(s, title)}
    <section class="transfer"><b id="tTitle"></b><span id="tSub"></span><div class="bar"><i id="tBar"></i></div></section>
    <div class="stats">
      <div class="stat"><span>Berhasil</span><b id="cDone">0</b></div>
      <div class="stat"><span>Sudah ada</span><b id="cExists">0</b></div>
      <div class="stat"><span>Gagal</span><b id="cFailed">0</b></div>
    </div>
    <h2>Aktivitas file</h2>
    <div class="activity" id="activity"></div>
    <div class="footer" id="tFooter">${done ? `
      <button class="btn w174" type="button" id="newDl">Unduhan baru ${ico('plus')}</button>
      <div class="spacer"></div>
      <button class="btn w205" type="button" id="retryFailed" hidden>Ulangi yang gagal ${ico('refresh')}</button>
      <button class="btn primary w214" type="button" id="openFolder">Buka folder ${ico('folderW')}</button>` : `
      <div class="spacer"></div>
      <button class="btn" type="button" id="stop">Hentikan</button>`}
    </div>`;
}

function bindTransfer(root, s) {
  const on = (id, fn) => { const el = $(id, root); if (el) el.onclick = fn; };
  on('#newDl', () => call('home'));
  on('#retryFailed', () => call('retry_failed'));
  on('#openFolder', () => api.open_target());
  on('#stop', () => api.cancel());
  updateTransfer(s);
}

function updateTransfer(s) {
  const d = s.download;
  const r = s.result;
  const done = s.view === 'done';
  $('#tTitle').textContent = `${d.processed} dari ${d.total} video diproses`;
  let sub = d.current ? `Mengunduh: ${d.current}` : 'Mengunduh file berikutnya…';
  if (done) sub = d.error || (d.cancelled ? `Dihentikan · ${d.summary}` : 'Selesai');
  $('#tSub').textContent = sub;
  $('#tBar').style.width = `${Math.round(d.fraction * 1000) / 10}%`;
  $('#cDone').textContent = d.counts.done;
  $('#cExists').textContent = d.counts.exists;
  const f = $('#cFailed');
  f.textContent = d.counts.failed;
  f.classList.toggle('red', d.counts.failed > 0);
  const rf = $('#retryFailed');
  if (rf) rf.hidden = !d.counts.failed;
  const where = `${r.platform_name} / ${r.source}`;
  const items = done ? [...r.items].sort((a, b) => (b.status === 'gagal') - (a.status === 'gagal')) : r.items;
  $('#activity').innerHTML = items.map((it) => {
    const failed = it.status === 'gagal';
    const wait = it.status === 'menunggu';
    const name = it.file || it.title;
    const sub = it.status === 'berhasil' ? where : (it.sub || (wait ? 'Dalam antrean' : where));
    return `<div class="arow" data-id="${esc(it.id)}">
      <div class="box">${ico(failed ? 'film21Red' : 'film21')}</div>
      <div class="t"><b title="${esc(name)}">${esc(name)}</b><span title="${esc(sub)}">${esc(sub)}</span></div>
      <div class="s${failed ? ' red' : wait ? ' wait' : ''}">${esc(it.state)}</div></div>`;
  }).join('');
  const cur = r.items.find((it) => it.status === 'mengunduh');
  if (cur && cur.id !== lastCurrent) {
    lastCurrent = cur.id;
    $(`.arow[data-id="${CSS.escape(cur.id)}"]`)?.scrollIntoView({ block: 'nearest' });
  }
}

/* -------------------------------------------------------------- render */
function apply(s) {
  S = s;
  $('#crumb').innerHTML = CRUMB[s.view] ? `<span class="slash">/</span><span>${esc(CRUMB[s.view])}</span>` : '';
  const key = viewKey(s);
  const root = $('#app');
  if (key !== renderedKey) {
    renderedKey = key;
    lastCurrent = '';
    if (s.view === 'home') { root.innerHTML = renderHome(s); bindHome(root); }
    else if (s.view === 'form') { root.innerHTML = renderForm(s); bindForm(root, s); }
    else if (s.view === 'preview') { root.innerHTML = renderPreview(s); bindPreview(root); }
    else { root.innerHTML = renderTransfer(s); bindTransfer(root, s); }
    root.scrollTop = 0;
    return;
  }
  if (s.view === 'form') updateForm(s);
  else if (s.view === 'progress' || s.view === 'done') updateTransfer(s);
}

let lastVersion = -1;
async function poll() {
  try {
    const s = await api.state();
    if (s.version !== lastVersion) {
      lastVersion = s.version;
      apply(s);
    }
  } catch (e) {
    console.error(e);
  }
}

function start() {
  api = window.pywebview.api;
  $('#brand').onclick = () => call('home');
  $('#openDownloads').onclick = () => api.open_downloads();
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && $('#modal').classList.contains('open')) $('#modalCancel').click();
  });
  poll();
  setInterval(poll, 250);
}

if (window.pywebview && window.pywebview.api) start();
else window.addEventListener('pywebviewready', start);
