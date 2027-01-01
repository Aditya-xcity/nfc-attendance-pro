/* Dashboard: status, active session, recent sessions, student count (all from the API). */
(function () {
  "use strict";
  var el = App.el, icon = App.icon;

  function renderHero(d) {
    var hero = document.getElementById("hero");
    App.clear(hero);
    var s = d.active_session;
    if (s) {
      hero.appendChild(el("div", { class: "banner" },
        el("div", null,
          el("div", { class: "banner-title" }, icon("radio", 18), "Session in progress"),
          el("p", { class: "sub" }, [s.subject, s.section].filter(Boolean).join(" - ") + (s.started_at ? ", started " + App.formatTime(s.started_at) : ""))),
        el("a", { class: "btn btn-primary btn-lg", href: "/session/live" }, icon("play", 18), "Resume session")));
    } else {
      hero.appendChild(el("div", { class: "card start-card" },
        el("div", null, el("h2", null, "Ready to take attendance"),
          el("p", { class: "muted small" }, d.students_total ? "Choose a section and subject, then tap cards on the reader." : "Add students and register their cards before starting a session.")),
        el("a", { class: "btn btn-primary btn-lg", href: "/session/new" }, icon("play", 18), "Start session")));
    }
  }

  function renderRecent(list) {
    var ul = document.getElementById("recent");
    App.clear(ul);
    if (!list.length) {
      ul.appendChild(el("li", null, App.empty({ icon: "history", title: "No sessions yet", text: "Completed sessions will appear here with attendance figures." })));
      return;
    }
    list.forEach(function (s) {
      var st = s.stats || {};
      ul.appendChild(el("li", null, el("a", { class: "list-row", href: "/history/" + encodeURIComponent(s.session_id) },
        el("div", { class: "grow" },
          el("div", { class: "cell-title ellipsis" }, s.subject || "Untitled session"),
          el("div", { class: "cell-sub" }, [s.section, App.formatDateTime(s.started_at)].filter(Boolean).join(" - "))),
        el("div", { class: "end" },
          el("div", { class: "num cell-title" }, (st.present || 0) + " / " + (st.total || 0)),
          s.status === "active" ? App.pill("primary", "Active") : el("div", { class: "cell-sub" }, App.pct(st.percent))),
        icon("chevron-right", 16, "chev"))));
    });
  }

  function renderOverview(d) {
    var o = document.getElementById("overview");
    App.clear(o);
    var t = d.today || {};
    [["Students", d.students_total], ["Sections", (d.sections || []).length],
     ["Sessions today", t.sessions], ["Present today", t.present_records]].forEach(function (x) {
      o.appendChild(el("div", { class: "stat" }, el("div", { class: "stat-label" }, x[0]), el("div", { class: "stat-value" }, String(x[1] == null ? 0 : x[1]))));
    });
    var tile = document.getElementById("tile-students");
    if (tile) tile.textContent = d.students_total + (d.students_total === 1 ? " student" : " students");
  }

  function renderDevices(s) {
    var box = document.getElementById("devices");
    App.clear(box);
    var r = s.reader || {}, c = s.camera || {};
    var rOk = r.state === "connected" || r.state === "demo", cOk = c.state === "ready" || c.state === "demo";
    function label(st, okText) { return st === "demo" ? "Demo" : okText || String(st || "unknown").replace(/_/g, " "); }
    function dev(ic, name, ok, text, detail) {
      return el("div", { class: "device" }, el("div", { class: "device-icon" }, icon(ic, 18)),
        el("div", null, el("div", { class: "device-name" }, name + " ", App.pill(ok ? "success" : "warning", text)),
          detail ? el("div", { class: "device-detail" }, detail) : null));
    }
    box.appendChild(dev("nfc", r.name || "NFC reader", rOk, label(r.state, rOk ? "Connected" : null), r.detail));
    box.appendChild(dev(cOk ? "camera" : "camera-off", "Camera", cOk, label(c.state, cOk ? "Ready" : null), c.detail));
  }

  function fail(err) {
    var hero = document.getElementById("hero");
    App.clear(hero);
    hero.appendChild(App.errorAlert("Could not load dashboard data: " + err.message));
    renderRecent([]);
  }

  App.api("/api/dashboard").then(function (d) { renderHero(d); renderRecent(d.recent_sessions || []); renderOverview(d); }, fail);
  if (App.lastStatus) renderDevices(App.lastStatus);
  document.addEventListener("app:status", function (e) { renderDevices(e.detail); });
})();
