(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var el = App.el, clear = App.clear;

  function setText(id, value) { $(id).textContent = value; }

  function setPill(node, tone, iconName, text) {
    node.className = 'pill pill-' + tone;
    clear(node);
    if (iconName) node.appendChild(App.icon(iconName, 14));
    node.appendChild(document.createTextNode(text));
  }

  function showError(node, message) {
    node.textContent = message || '';
    node.hidden = !message;
  }

  function showFormError(message) {
    showError($('form-error-text'), message);
    $('form-error').hidden = !message;
  }

  /* ------------------------------------------------------------ setup page */

  function initSetup() {
    var form = $('setup-form');
    var sectionSel = $('f-section');
    var startBtn = $('start-btn');

    function pad(n) { return (n < 10 ? '0' : '') + n; }
    var now = new Date();
    $('f-start').value = pad(now.getHours()) + ':' + pad(now.getMinutes());
    $('f-end').value = pad((now.getHours() + 1) % 24) + ':' + pad(now.getMinutes());

    App.api('/api/sections').then(function (data) {
      clear(sectionSel);
      var list = data.sections || [];
      if (!list.length) {
        sectionSel.appendChild(el('option', { value: '' }, 'No sections yet'));
        showFormError('There are no students yet. Add students before starting a session.');
        return;
      }
      sectionSel.appendChild(el('option', { value: '' }, 'Select a section'));
      list.forEach(function (s) { sectionSel.appendChild(el('option', { value: s }, s)); });
      sectionSel.disabled = false;
    }).catch(function (err) {
      clear(sectionSel);
      sectionSel.appendChild(el('option', { value: '' }, 'Could not load sections'));
      showFormError(err.message);
    });

    function loadReadiness() {
      App.api('/api/status').then(function (st) {
        var r = st.reader || {}, c = st.camera || {};
        var rOk = r.state === 'connected' || r.state === 'demo';
        var cOk = c.state === 'ready' || c.state === 'demo';
        setText('ready-reader', (r.name ? r.name + '. ' : '') + (r.detail || (rOk ? 'Ready to scan.' : 'Not available.')));
        setText('ready-camera', c.detail || (cOk ? 'Ready to capture photographs.' : 'Not available.'));
        setPill($('ready-reader-pill'), rOk ? 'success' : 'error', rOk ? 'circle-check' : 'circle-x', r.state === 'demo' ? 'Simulated' : (rOk ? 'Ready' : 'Not ready'));
        setPill($('ready-camera-pill'), cOk ? 'success' : 'warning', cOk ? 'circle-check' : 'triangle-alert', c.state === 'demo' ? 'Simulated' : (cOk ? 'Ready' : 'Unavailable'));
        if (st.active_session) window.location.href = '/session/live';
      }).catch(function (err) {
        setText('ready-reader', err.message);
        setText('ready-camera', err.message);
      });
    }
    loadReadiness();
    $('ready-refresh').addEventListener('click', loadReadiness);

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      showFormError('');
      showError($('e-subject'), '');
      showError($('e-section'), '');
      showError($('e-start'), '');

      var subject = $('f-subject').value.trim();
      var section = sectionSel.value;
      var start = $('f-start').value;
      var end = $('f-end').value;
      var bad = null;

      if (!subject) { showError($('e-subject'), 'Enter the subject being taught.'); bad = bad || $('f-subject'); }
      if (!section) { showError($('e-section'), 'Choose a section.'); bad = bad || sectionSel; }
      if (!start || !end) { showError($('e-start'), 'Set both the start and end time.'); bad = bad || (start ? $('f-end') : $('f-start')); }
      else if (end <= start) { showError($('e-start'), 'Class end must be later than class start.'); bad = bad || $('f-end'); }
      if (bad) { bad.focus(); return; }

      startBtn.disabled = true;
      App.api('/api/sessions', { method: 'POST', body: { subject: subject, section: section, class_start: start, class_end: end } })
        .then(function () { window.location.href = '/session/live'; })
        .catch(function (err) {
          showFormError(err.message);
          startBtn.disabled = false;
        });
    });
  }

  /* ------------------------------------------------------------- live page */

  function initLive() {
    var root = $('live');
    var station = $('station');
    var demo = root.dataset.demo === 'true';

    var state = { session: null, roster: [], filter: 'all', query: '', reader: null, camera: null };
    var revertTimer = null, captureTimer = null, refreshTimer = null;

    /* ---- sound (off by default, created after a user gesture) ---- */
    var audio = { on: false, ctx: null };
    try { audio.on = localStorage.getItem('nfc.sound') === '1'; } catch (e) { /* storage unavailable */ }

    function renderSoundBtn() {
      var btn = $('sound-btn');
      btn.setAttribute('aria-pressed', audio.on ? 'true' : 'false');
      btn.classList.toggle('is-on', audio.on);
      setText('sound-label', audio.on ? 'Sound on' : 'Sound off');
    }
    function ensureAudio() {
      if (audio.ctx) { if (audio.ctx.state === 'suspended') audio.ctx.resume(); return; }
      var AC = window.AudioContext || window.webkitAudioContext;
      if (AC) { try { audio.ctx = new AC(); } catch (e) { audio.ctx = null; } }
    }
    function tone(freq, start, dur, type) {
      var c = audio.ctx, t = c.currentTime + start;
      var osc = c.createOscillator(), gain = c.createGain();
      osc.type = type; osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(0.18, t + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      osc.connect(gain); gain.connect(c.destination);
      osc.start(t); osc.stop(t + dur + 0.02);
    }
    function beep(kind) {
      if (!audio.on || !audio.ctx) return;
      if (kind === 'ok') { tone(660, 0, 0.12, 'sine'); tone(880, 0.12, 0.18, 'sine'); }
      else if (kind === 'warn') { tone(440, 0, 0.18, 'triangle'); tone(440, 0.24, 0.18, 'triangle'); }
      else { tone(220, 0, 0.3, 'square'); tone(165, 0.3, 0.35, 'square'); }
    }
    $('sound-btn').addEventListener('click', function () {
      audio.on = !audio.on;
      try { localStorage.setItem('nfc.sound', audio.on ? '1' : '0'); } catch (e) { /* ignore */ }
      if (audio.on) { ensureAudio(); beep('ok'); }
      renderSoundBtn();
    });
    if (audio.on) document.addEventListener('pointerdown', ensureAudio, { once: true });
    renderSoundBtn();

    /* ---- stats ---- */
    function renderStats(s) {
      if (!s) return;
      setText('st-total', s.total);
      setText('st-present', s.present);
      setText('st-absent', s.absent);
      setText('st-pct', Number(s.percent).toFixed(1) + '%');
      var bar = $('st-bar');
      bar.setAttribute('aria-valuenow', String(Math.round(s.percent)));
      bar.firstElementChild.style.width = Math.max(0, Math.min(100, s.percent)) + '%';
    }

    /* ---- roster ---- */
    var rosterList = $('roster-list');

    function rosterActionRequest(item) {
      var isPresent = item.status === 'present';
      var req = isPresent
        ? App.api('/api/sessions/active/attendance/' + encodeURIComponent(item.student_id), { method: 'DELETE' })
        : App.api('/api/sessions/active/attendance', { method: 'POST', body: { student_id: item.student_id } });
      return req.then(function () {
        App.toast(isPresent ? item.name + ' marked absent.' : item.name + ' marked present.', 'success');
        $('announce').textContent = item.name + (isPresent ? ' marked absent.' : ' marked present manually.');
        return refresh(item.student_id);
      }).catch(function (err) {
        App.toast(err.message, 'error');
        return refresh(item.student_id);
      });
    }

    function renderRoster(focusId) {
      var q = state.query.trim().toLowerCase();
      var present = 0, absent = 0;
      state.roster.forEach(function (r) { if (r.status === 'present') present++; else absent++; });
      setText('c-all', state.roster.length);
      setText('c-present', present);
      setText('c-absent', absent);

      var rows = state.roster.filter(function (r) {
        if (state.filter !== 'all' && r.status !== state.filter) return false;
        return !q || (r.name || '').toLowerCase().indexOf(q) !== -1 || String(r.roll_no || '').toLowerCase().indexOf(q) !== -1;
      });

      clear(rosterList);
      if (!rows.length) {
        rosterList.appendChild(el('li', { class: 'empty' }, state.roster.length ? 'No students match.' : 'No students in this section.'));
        return;
      }
      rows.forEach(function (r) {
        var isPresent = r.status === 'present';
        var pill = el('span', { class: 'pill ' + (isPresent ? 'pill-success' : 'pill-neutral') },
          App.icon(isPresent ? 'circle-check' : 'user-x', 14), isPresent ? 'Present' : 'Absent');
        var btn = el('button', {
          type: 'button', class: 'btn btn-sm ' + (isPresent ? 'btn-ghost' : 'btn-secondary'), 'data-id': r.student_id,
          'aria-label': (isPresent ? 'Undo attendance for ' : 'Mark present: ') + r.name
        }, App.icon(isPresent ? 'rotate-ccw' : 'user-check', 16), isPresent ? 'Undo' : 'Mark present');
        btn.addEventListener('click', function () {
          btn.disabled = true;
          rosterActionRequest(r);
        });
        var meta = el('span', { class: 'roster-meta muted' }, 'Roll ' + (r.roll_no || '-') + (isPresent && r.method === 'manual' ? ' · manual' : ''));
        rosterList.appendChild(el('li', { class: 'roster-row' + (isPresent ? ' is-present' : '') },
          el('div', { class: 'roster-who' }, el('strong', null, r.name), meta),
          el('span', { class: 'roster-time muted' }, isPresent && r.time ? String(r.time) : ''),
          pill, btn));
      });
      if (focusId) {
        var target = rosterList.querySelector('button[data-id="' + (window.CSS && CSS.escape ? CSS.escape(focusId) : focusId) + '"]');
        if (target) target.focus();
      }
    }

    $('r-search').addEventListener('input', function (e) { state.query = e.target.value; renderRoster(); });
    $('r-filter').addEventListener('click', function (e) {
      var b = e.target.closest('button[data-f]');
      if (!b) return;
      state.filter = b.dataset.f;
      Array.prototype.forEach.call($('r-filter').querySelectorAll('button'), function (x) {
        x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
      });
      renderRoster();
    });

    /* ---- authoritative data ---- */
    function refresh(focusId) {
      return App.api('/api/sessions/active').then(function (data) {
        state.session = data.session;
        state.roster = data.roster || [];
        renderHeader();
        renderStats(data.stats);
        renderRoster(focusId);
        return data;
      }).catch(function (err) {
        if (/no active/i.test(err.message) || /not found/i.test(err.message)) { window.location.href = '/session/new'; return null; }
        App.toast(err.message, 'error');
        return null;
      });
    }
    function scheduleRefresh() {
      clearTimeout(refreshTimer);
      refreshTimer = setTimeout(refresh, 200);
    }
    function renderHeader() {
      var s = state.session;
      if (!s) return;
      setText('s-subject', s.subject);
      setText('s-meta', 'Section ' + s.section + ' · ' + s.class_start + ' to ' + s.class_end);
      document.title = s.subject + ' - Live session';
    }

    /* ---- scanner station ---- */
    var SCAN = {
      waiting:       { icon: 'nfc', title: 'Ready for a card', detail: 'Hold a student ID card flat on the reader pad.', foot: 'Waiting for card' },
      detected:      { icon: 'radio', title: 'Card detected', detail: 'Keep the card on the pad.', foot: 'Reading card' },
      capturing:     { icon: 'camera', title: 'Capturing photograph', detail: 'Look at the camera.', foot: 'Capturing photograph' },
      recorded:      { icon: 'circle-check', title: 'Attendance recorded', detail: '', foot: 'Recorded' },
      warning:       { icon: 'triangle-alert', title: 'Recorded, photograph failed', detail: '', foot: 'Recorded, no photo' },
      duplicate:     { icon: 'triangle-alert', title: 'Already marked present', detail: '', foot: 'Duplicate scan' },
      unregistered:  { icon: 'circle-x', title: 'Card not registered', detail: '', foot: 'Unregistered card' },
      wrong_section: { icon: 'triangle-alert', title: 'Wrong section', detail: '', foot: 'Wrong section' },
      error:         { icon: 'circle-x', title: 'Scan failed', detail: '', foot: 'Scan failed' },
      disconnected:  { icon: 'circle-x', title: 'Scanner disconnected', detail: 'Connect the NFC reader. Scans will resume automatically.', foot: 'Reader offline' }
    };

    function readerBad() {
      return state.reader && state.reader.state !== 'connected' && state.reader.state !== 'demo';
    }
    function baseState() {
      if (readerBad()) {
        var d = state.reader.detail;
        return { key: 'disconnected', detail: d ? d + '. Scans will resume automatically.' : null };
      }
      return { key: 'waiting' };
    }

    function setScan(key, detail, opts) {
      opts = opts || {};
      var def = SCAN[key];
      station.dataset.state = key;
      setText('scan-title', def.title);
      setText('scan-detail', detail || def.detail);
      $('scan-detail').title = detail || def.detail;
      var ico = $('scan-ico');
      clear(ico);
      ico.appendChild(App.icon(def.icon, 22));
      setText('card-status', def.foot);
      var reg = $('scan-register');
      reg.hidden = !opts.uid;
      if (opts.uid) reg.href = '/students/new?uid=' + encodeURIComponent(opts.uid);
    }

    function showBase() {
      var b = baseState();
      setScan(b.key, b.detail);
    }

    function holdThenRevert(ms) {
      clearTimeout(revertTimer);
      revertTimer = setTimeout(showBase, ms || 6000);
    }

    function setCardFace(s, photoUrl) {
      setText('card-name', s ? s.name : 'Tap a card');
      setText('card-roll', 'Roll ' + (s && s.roll_no ? s.roll_no : '-'));
      setText('card-enr', 'Enrollment ' + (s && s.enrollment_no ? s.enrollment_no : '-'));
      setText('card-sec', 'Section ' + (s && s.section ? s.section : '-'));
      setPhoto($('card-photo'), $('card-photo-ph'), photoUrl);
    }
    function setPhoto(img, ph, url) {
      if (url) { img.src = url; img.hidden = false; ph.hidden = true; }
      else { img.removeAttribute('src'); img.hidden = true; ph.hidden = false; }
    }

    var RESULT_TONE = {
      recorded: ['success', 'circle-check', 'Recorded'],
      warning: ['warning', 'triangle-alert', 'Recorded, no photo'],
      duplicate: ['warning', 'triangle-alert', 'Already present'],
      unregistered: ['error', 'circle-x', 'Unregistered'],
      wrong_section: ['warning', 'triangle-alert', 'Wrong section'],
      error: ['error', 'circle-x', 'Failed']
    };

    function renderLatest(r, key) {
      $('latest-empty').hidden = true;
      $('latest').hidden = false;
      var s = r.student;
      var tone = RESULT_TONE[key] || RESULT_TONE.error;
      setPill($('lt-pill'), tone[0], tone[1], tone[2]);
      setText('lt-name', s ? s.name : (r.uid ? 'Card ' + r.uid : 'Unknown card'));
      setText('lt-roll', s && s.roll_no ? s.roll_no : '-');
      setText('lt-enr', s && s.enrollment_no ? s.enrollment_no : '-');
      setText('lt-sec', s && s.section ? s.section : '-');
      setText('lt-time', r.time || '-');
      setText('lt-msg', r.message || '');
      setPhoto($('lt-photo'), $('lt-photo-ph'), r.photo_url);
      setText('lt-photo-msg', r.photo_error ? 'Photo failed' : (key === 'recorded' ? 'No photograph' : 'No photograph taken'));
    }

    function applyResult(r, announce) {
      clearTimeout(captureTimer);
      var key = r.result;
      if (key === 'recorded' && r.photo_error) key = 'warning';
      if (!SCAN[key]) key = 'error';
      var detail = r.message || '';
      if (key === 'warning') detail = (detail ? detail + ' ' : '') + 'Photo: ' + r.photo_error;
      renderLatest(r, key);
      setCardFace(r.student, r.photo_url);
      if (announce) {
        setScan(key, detail, { uid: key === 'unregistered' ? r.uid : null });
        holdThenRevert(key === 'unregistered' ? 10000 : 6000);
        var who = r.student ? r.student.name : 'Unknown card';
        $('announce').textContent = SCAN[key].title + '. ' + who + '. ' + (r.message || '');
        beep(key === 'recorded' ? 'ok' : (key === 'duplicate' || key === 'warning' || key === 'wrong_section' ? 'warn' : 'err'));
      }
    }

    /* ---- camera ---- */
    var cam = { loaded: false };
    function camOff(reason) {
      var img = $('cam-img');
      img.removeAttribute('src');
      img.hidden = true;
      cam.loaded = false;
      $('cam-off').hidden = false;
      setText('cam-reason', reason || 'The camera is not available.');
    }
    function camOn() {
      var img = $('cam-img');
      $('cam-off').hidden = true;
      img.hidden = false;
      cam.loaded = true;
      img.src = '/camera/stream?r=' + Date.now();
    }
    function applyCamera(c) {
      state.camera = c || {};
      var ok = state.camera.state === 'ready' || state.camera.state === 'demo';
      var pill = $('cam-pill');
      setPill(pill, ok ? 'success' : 'warning', ok ? 'camera' : 'camera-off', state.camera.state === 'demo' ? 'Simulated' : (ok ? 'Ready' : 'Unavailable'));
      if (ok) { if (!cam.loaded) camOn(); }
      else camOff(state.camera.detail || 'Camera state: ' + (state.camera.state || 'unknown') + '.');
    }
    $('cam-img').addEventListener('error', function () {
      if (cam.loaded) {
        camOff('The camera stream stopped. Press Retry to reconnect.');
        setPill($('cam-pill'), 'warning', 'camera-off', 'Stream stopped');
      }
    });
    $('cam-retry').addEventListener('click', function () {
      App.api('/api/status').then(function (st) {
        applyReader(st.reader);
        cam.loaded = false;
        applyCamera(st.camera);
      }).catch(function (err) { camOff(err.message); });
    });

    /* ---- reader ---- */
    function applyReader(r) {
      state.reader = r || null;
      var pill = $('reader-pill');
      if (!r) return;
      if (readerBad()) setPill(pill, 'error', 'circle-x', r.state === 'unavailable' ? 'Reader unavailable' : 'Reader disconnected');
      else setPill(pill, 'success', 'circle-check', r.state === 'demo' ? 'Simulated reader' : 'Reader connected');
      var cur = station.dataset.state;
      if (cur === 'waiting' || cur === 'disconnected') showBase();
    }

    /* ---- sockets ---- */
    var firstConnect = true;
    var banner = $('conn-banner');
    var ending = false;
    var socket = io({ transports: ['polling'] });
    socket.on('connect', function () {
      banner.hidden = true;
      if (!firstConnect) {
        refresh();
        App.api('/api/status').then(function (st) { applyReader(st.reader); }).catch(function () {});
      }
      firstConnect = false;
    });
    socket.on('disconnect', function () { if (!ending) banner.hidden = false; });
    socket.on('connect_error', function () { if (!ending) banner.hidden = false; });
    socket.on('reader_status', applyReader);
    socket.on('scan_detected', function (d) {
      clearTimeout(revertTimer);
      clearTimeout(captureTimer);
      setCardFace(d.student ? { name: d.student.name, roll_no: d.student.roll_no } : { name: 'Reading card...' }, null);
      setScan('detected', d.student ? d.student.name + ' (roll ' + d.student.roll_no + ')' : 'Checking card ' + (d.uid || '') + '.');
      captureTimer = setTimeout(showBase, 20000);
    });
    socket.on('scan_status', function (d) {
      if (d && d.stage === 'capturing') setScan('capturing');
    });
    socket.on('scan_result', function (r) {
      renderStats(r.stats);
      applyResult(r, true);
      if (r.photo_error) App.api('/api/status').then(function (st) { applyCamera(st.camera); }).catch(function () {});
      scheduleRefresh();
    });
    socket.on('roster_changed', function (d) {
      if (d && d.stats) renderStats(d.stats);
      scheduleRefresh();
    });

    /* ---- controls ---- */
    $('reset-btn').addEventListener('click', function () {
      var present = $('st-present').textContent;
      App.confirm({
        title: 'Reset this session?',
        message: 'Today’s ' + present + ' attendance record(s) for this session will be voided and every student goes back to absent. The records stay in history but no longer count. The session keeps running and cards can be scanned again.',
        confirmLabel: 'Reset session', danger: true
      }).then(function (ok) {
        if (!ok) return;
        App.api('/api/sessions/active/reset', { method: 'POST' }).then(function () {
          App.toast('Session reset. All students are absent again.', 'success');
          $('latest').hidden = true;
          $('latest-empty').hidden = false;
          setCardFace(null, null);
          showBase();
          return refresh();
        }).catch(function (err) { App.toast(err.message, 'error'); });
      });
    });

    $('end-btn').addEventListener('click', function () {
      var present = $('st-present').textContent, absent = $('st-absent').textContent;
      App.confirm({
        title: 'End this session?',
        message: 'Scanning stops, the camera is released and a PDF report is generated with ' + present + ' present and ' + absent + ' absent. A session that has ended cannot be reopened.',
        confirmLabel: 'End and generate PDF', danger: true
      }).then(function (ok) {
        if (!ok) return;
        var btn = $('end-btn');
        btn.disabled = true;
        App.api('/api/sessions/active/end', { method: 'POST' }).then(function (res) {
          camOff('The session has ended.');
          ending = true; banner.hidden = true;
          try { socket.close(); } catch (e) { /* ignore */ }
          showEndDialog(res);
        }).catch(function (err) {
          btn.disabled = false;
          App.toast(err.message, 'error');
        });
      });
    });

    function showEndDialog(res) {
      var s = res.stats || {};
      var body = [el('p', null, 'Final attendance: ' + s.present + ' of ' + s.total + ' present (' + Number(s.percent).toFixed(1) + '%).')];
      var actions = [];
      if (res.report && res.report.url) {
        body.push(el('p', { class: 'muted' }, 'The PDF report is ready.'));
        actions.push(el('a', { class: 'btn btn-primary', href: res.report.url, download: '' }, App.icon('download', 16), 'Download PDF'));
      } else {
        body.push(el('p', { class: 'dlg-warn' }, 'The report could not be generated' + (res.report_error ? ': ' + res.report_error : '.') + ' Attendance is saved; you can generate it again from History.'));
      }
      actions.push(el('a', { class: 'btn btn-secondary', href: '/history' }, 'View history'));
      actions.push(el('a', { class: 'btn btn-ghost', href: '/session/new' }, 'Start new session'));
      var dlg = el('dialog', { class: 'dialog', 'aria-labelledby': 'end-dlg-h' },
        el('div', { class: 'dialog-head' }, el('h2', { id: 'end-dlg-h' }, 'Session ended')),
        el('div', { class: 'dialog-body' }, body),
        el('div', { class: 'dialog-foot' }, actions));
      dlg.addEventListener('cancel', function (e) { e.preventDefault(); });
      document.body.appendChild(dlg);
      if (dlg.showModal) dlg.showModal(); else dlg.setAttribute('open', '');
    }

    /* ---- demo ---- */
    function initDemo() {
      $('demo-panel').hidden = false;
      var sel = $('demo-card');
      App.api('/api/demo/cards').then(function (d) {
        (d.cards || []).forEach(function (c) {
          sel.appendChild(el('option', { value: c.uid }, c.name + (c.note ? ' (' + c.note + ')' : '')));
        });
      }).catch(function (err) { App.toast(err.message, 'error'); });
      $('demo-btn').addEventListener('click', function () {
        if (!sel.value) return;
        var btn = $('demo-btn');
        btn.disabled = true;
        App.api('/api/demo/scan', { method: 'POST', body: { uid: sel.value } })
          .catch(function (err) { App.toast(err.message, 'error'); })
          .then(function () { btn.disabled = false; });
      });
    }

    /* ---- layout: fill the viewport on wide screens ---- */
    function fit() {
      if (window.innerWidth < 1100) { root.style.height = ''; return; }
      var top = root.getBoundingClientRect().top + window.scrollY;
      var h = Math.max(520, window.innerHeight - top - 16);
      root.style.height = h + 'px';
      var extra = document.documentElement.scrollHeight - window.innerHeight;
      if (extra > 0) root.style.height = Math.max(520, h - extra) + 'px';
    }
    window.addEventListener('resize', fit);
    fit();

    /* ---- boot ---- */
    App.api('/api/status').then(function (st) {
      applyReader(st.reader);
      applyCamera(st.camera);
    }).catch(function (err) { camOff(err.message); });

    refresh().then(function (data) {
      if (data && data.last_scan) applyResult(data.last_scan, false);
      fit();
    });
    if (demo) initDemo();
  }

  if ($('setup-form')) initSetup();
  else if ($('live')) initLive();
})();
