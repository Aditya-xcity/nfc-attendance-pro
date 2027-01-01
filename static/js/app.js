/* Shared client helpers. Exposes window.App. Never inserts data with innerHTML. */
(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var XLINK = "http://www.w3.org/1999/xlink";

  function csrfToken() {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.content : "";
  }

  /** Safe DOM builder: el("div", {class:"x", dataset:{a:1}, onclick:fn}, "text", node, [more]) */
  function el(tag, attrs) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "class") node.className = v;
        else if (k === "text") node.textContent = v;
        else if (k === "dataset") Object.keys(v).forEach(function (d) { node.dataset[d] = v[d]; });
        else if (k.indexOf("on") === 0 && typeof v === "function") node.addEventListener(k.slice(2), v);
        else if (v === true) node.setAttribute(k, "");
        else node.setAttribute(k, v);
      });
    }
    append(node, Array.prototype.slice.call(arguments, 2));
    return node;
  }

  function append(node, children) {
    children.forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      if (Array.isArray(c)) append(node, c);
      else if (c instanceof Node) node.appendChild(c);
      else node.appendChild(document.createTextNode(String(c)));
    });
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
    return node;
  }

  function icon(name, size, cls) {
    size = size || 18;
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "icon" + (cls ? " " + cls : ""));
    svg.setAttribute("width", size);
    svg.setAttribute("height", size);
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    var use = document.createElementNS(SVG_NS, "use");
    use.setAttribute("href", "#i-" + name);
    use.setAttributeNS(XLINK, "xlink:href", "#i-" + name);
    svg.appendChild(use);
    return svg;
  }

  function api(url, opts) {
    opts = opts || {};
    var method = (opts.method || "GET").toUpperCase();
    var headers = { Accept: "application/json" };
    var init = { method: method, headers: headers, credentials: "same-origin" };
    if (method !== "GET" && method !== "HEAD") headers["X-CSRF-Token"] = csrfToken();
    if (opts.body !== undefined && opts.body !== null) {
      if (typeof FormData !== "undefined" && opts.body instanceof FormData) {
        init.body = opts.body;
      } else {
        headers["Content-Type"] = "application/json";
        init.body = JSON.stringify(opts.body);
      }
    }
    return fetch(url, init).then(function (res) {
      if (res.status === 401) {
        if (location.pathname !== "/login") {
          location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search);
        }
        var e401 = new Error("Your session has expired. Please sign in again.");
        e401.status = 401;
        throw e401;
      }
      return res.text().then(function (text) {
        var data = null;
        if (text) { try { data = JSON.parse(text); } catch (e) { data = null; } }
        if (!res.ok || (data && data.ok === false)) {
          var err = new Error((data && data.error) || "Request failed (HTTP " + res.status + ").");
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data || { ok: true };
      });
    }, function () {
      var e = new Error("Cannot reach the server. Check the connection and try again.");
      e.status = 0;
      throw e;
    });
  }

  var TOAST_ICONS = { info: "info", success: "circle-check", warning: "triangle-alert", error: "circle-x" };
  function toast(message, type) {
    type = TOAST_ICONS[type] ? type : "info";
    var host = document.getElementById("toasts");
    if (!host) return;
    var node = el("div", { class: "toast toast-" + type, role: type === "error" ? "alert" : "status" },
      icon(TOAST_ICONS[type], 18), el("span", null, message),
      el("button", { type: "button", class: "btn btn-ghost btn-sm btn-icon", "aria-label": "Dismiss", onclick: function () { remove(); } }, icon("x", 16)));
    var timer = setTimeout(remove, type === "error" ? 8000 : 4500);
    function remove() { clearTimeout(timer); if (node.parentNode) node.parentNode.removeChild(node); }
    host.appendChild(node);
    while (host.children.length > 4) host.removeChild(host.firstChild);
  }

  function confirmDialog(o) {
    o = o || {};
    return new Promise(function (resolve) {
      var result = false;
      var titleId = "dlg-title-" + Date.now();
      var cancelBtn = el("button", { type: "button", class: "btn btn-secondary", onclick: function () { dlg.close(); } }, o.cancelLabel || "Cancel");
      var okBtn = el("button", { type: "button", class: "btn " + (o.danger ? "btn-danger" : "btn-primary"), onclick: function () { result = true; dlg.close(); } }, o.confirmLabel || "Confirm");
      var dlg = el("dialog", { class: "dialog", "aria-labelledby": titleId },
        el("div", { class: "dialog-head" }, el("h2", { id: titleId }, o.title || "Are you sure?")),
        el("div", { class: "dialog-body" }, o.message || ""),
        el("div", { class: "dialog-foot" }, cancelBtn, okBtn));
      dlg.addEventListener("close", function () { dlg.remove(); resolve(result); });
      document.body.appendChild(dlg);
      dlg.showModal();
      (o.danger ? cancelBtn : okBtn).focus();
    });
  }

  // Generic dialog shell: returns {dialog, body, foot, close}; the caller fills body and foot.
  function dialog(o) {
    o = o || {};
    var titleId = "dlg-" + Math.random().toString(36).slice(2);
    var body = el("div", { class: "dialog-body form" });
    var foot = el("div", { class: "dialog-foot" });
    var dlg = el("dialog", { class: "dialog " + (o.className || ""), "aria-labelledby": titleId },
      el("div", { class: "dialog-head" },
        el("h2", { id: titleId }, o.title || ""),
        el("button", { type: "button", class: "btn btn-ghost btn-icon btn-sm", "aria-label": "Close", onclick: function () { dlg.close(); } }, icon("x", 18))),
      body, foot);
    dlg.addEventListener("close", function () { dlg.remove(); if (o.onClose) o.onClose(); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
    document.body.appendChild(dlg);
    dlg.showModal();
    return { dialog: dlg, body: body, foot: foot, close: function () { dlg.close(); } };
  }

  function photo(url, caption) {
    var d = dialog({ title: caption || "Photo", className: "dialog-media" });
    d.dialog.querySelector(".dialog-body").className = "";
    d.body.appendChild(el("img", { class: "dialog-photo", src: url, alt: caption ? "Photo of " + caption : "Attendance photo" }));
    d.foot.appendChild(el("button", { type: "button", class: "btn btn-secondary", onclick: d.close }, "Close"));
  }

  function parseDate(s) {
    if (!s) return null;
    if (s instanceof Date) return s;
    var d = new Date(String(s).replace(" ", "T"));
    return isNaN(d.getTime()) ? null : d;
  }
  function two(n) { return (n < 10 ? "0" : "") + n; }
  function formatTime(s) {
    if (typeof s === "string" && /^\d{1,2}:\d{2}(:\d{2})?$/.test(s)) return s.slice(0, 5);
    var d = parseDate(s);
    return d ? two(d.getHours()) + ":" + two(d.getMinutes()) : (s || "");
  }
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function formatDate(s) {
    var d = parseDate(s);
    return d ? d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() : (s || "");
  }
  function formatDateTime(s) {
    var d = parseDate(s);
    return d ? formatDate(d) + ", " + formatTime(d) : (s || "");
  }
  function pct(n) {
    var v = Number(n);
    if (!isFinite(v)) return "0%";
    return (Math.round(v * 10) / 10).toFixed(1).replace(/\.0$/, "") + "%";
  }
  function formatSize(bytes) {
    var n = Number(bytes) || 0;
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(1) + " MB";
  }
  function debounce(fn, ms) {
    var t;
    return function () { var a = arguments, c = this; clearTimeout(t); t = setTimeout(function () { fn.apply(c, a); }, ms || 250); };
  }

  function pill(type, text) { return el("span", { class: "pill pill-" + type }, text); }
  function errorAlert(message) {
    return el("div", { class: "alert alert-error", role: "alert" }, icon("circle-x", 18), el("span", null, message));
  }
  function empty(o) {
    return el("div", { class: "empty" }, o.icon ? icon(o.icon, 32) : null,
      el("h3", null, o.title), o.text ? el("p", null, o.text) : null, o.action || null);
  }
  function percentCell(stats) {
    var p = Number(stats && stats.percent) || 0;
    var fill = el("span");
    fill.style.width = Math.max(0, Math.min(100, p)) + "%"; // CSSOM is allowed under style-src 'self'
    var bar = el("span", { class: "pct-bar" + (p < 75 ? " low" : ""), role: "img", "aria-label": pct(p) }, fill);
    return el("span", { class: "nowrap num" }, bar, pct(p));
  }
  function fillSections(select, sections, selected) {
    Array.prototype.slice.call(select.options).forEach(function (o, i) { if (i > 0) select.removeChild(o); });
    (sections || []).forEach(function (s) { select.appendChild(el("option", { value: s, selected: s === selected }, s)); });
  }
  // Disables a button and shows a spinner; returns the function that restores it.
  function busy(btn, label) {
    var old = Array.prototype.slice.call(btn.childNodes);
    btn.disabled = true;
    btn.setAttribute("aria-busy", "true");
    clear(btn);
    append(btn, [icon("loader", 16, "spin"), label || ""]);
    return function () { btn.disabled = false; btn.removeAttribute("aria-busy"); clear(btn); append(btn, old); };
  }

  /* Status bar */
  var READER = {
    connected: ["success", "Reader connected"], disconnected: ["warning", "Reader disconnected"],
    unavailable: ["error", "Reader unavailable"], demo: ["primary", "Demo reader"]
  };
  var CAMERA = {
    ready: ["success", "Camera ready"], unavailable: ["error", "Camera unavailable"],
    permission_denied: ["error", "Camera access denied"], demo: ["primary", "Demo camera"]
  };
  function devicePill(map, state, detail, fallback) {
    var m = map[state] || ["neutral", fallback];
    var p = el("span", { class: "pill pill-" + m[0] }, m[1]);
    if (detail) p.title = detail;
    return p;
  }
  var App = { lastStatus: null };
  function renderStatus(s) {
    var bar = document.getElementById("statusbar");
    if (!bar) return;
    clear(bar);
    var r = s.reader || {}, c = s.camera || {};
    bar.appendChild(devicePill(READER, r.state, r.detail || r.name, "Reader unknown"));
    bar.appendChild(devicePill(CAMERA, c.state, c.detail, "Camera unknown"));
    if (r.detail && r.state !== "connected" && r.state !== "demo") bar.appendChild(el("span", { class: "muted" }, r.detail));
    if (s.demo) bar.appendChild(el("span", { class: "demo-note" }, icon("info", 14), "Demo mode: simulated reader and camera"));
  }
  function refreshStatus() {
    return api("/api/status").then(function (s) {
      App.lastStatus = s;
      renderStatus(s);
      document.dispatchEvent(new CustomEvent("app:status", { detail: s }));
      return s;
    }, function () {
      var bar = document.getElementById("statusbar");
      if (bar && !App.lastStatus) { clear(bar); bar.appendChild(pill("neutral", "Status unavailable")); }
    });
  }

  function initNav() {
    var btn = document.getElementById("nav-toggle"), bar = document.getElementById("topbar");
    if (!btn || !bar) return;
    btn.addEventListener("click", function () {
      var open = bar.classList.toggle("nav-open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  Object.assign(App, {
    api: api, toast: toast, confirm: confirmDialog, dialog: dialog, photo: photo,
    el: el, clear: clear, icon: icon, pill: pill, errorAlert: errorAlert, empty: empty, percentCell: percentCell,
    fillSections: fillSections, busy: busy, debounce: debounce, refreshStatus: refreshStatus,
    formatTime: formatTime, formatDate: formatDate, formatDateTime: formatDateTime,
    formatSize: formatSize, pct: pct
  });
  window.App = App;

  document.addEventListener("DOMContentLoaded", function () {
    initNav();
    if (document.getElementById("statusbar")) {
      refreshStatus();
      setInterval(function () { if (!document.hidden) refreshStatus(); }, 10000);
    }
  });
})();
