/* Session detail: meta, stats, roster with photos, exports. */
(function () {
  "use strict";
  var el = App.el, icon = App.icon;
  var $ = function (id) { return document.getElementById(id); };
  var sid = decodeURIComponent(location.pathname.replace(/\/+$/, "").split("/").pop());
  var roster = [];

  function fail(e) {
    $("error").appendChild(App.errorAlert(e.status === 404 ? "This session was not found." : "Could not load session: " + e.message));
  }

  function renderMeta(s, stats) {
    $("title").textContent = s.subject || "Untitled session";
    $("sub").textContent = [s.section, App.formatDate(s.started_at)].filter(Boolean).join(" - ");
    document.title = (s.subject || "Session") + " - NFC Attendance";
    var ex = $("export-btn");
    ex.href = "/api/sessions/" + encodeURIComponent(sid) + "/export.xlsx";
    $("actions").hidden = false;

    var st = $("stats"); App.clear(st);
    [["Students", stats.total, ""], ["Present", stats.present, "ok"], ["Absent", stats.absent, stats.absent ? "bad" : ""], ["Attendance", App.pct(stats.percent), ""]].forEach(function (x) {
      st.appendChild(el("div", { class: "stat" }, el("div", { class: "stat-label" }, x[0]), el("div", { class: "stat-value " + x[2] }, String(x[1]))));
    });

    var status = $("status"); App.clear(status);
    status.appendChild(s.status === "active" ? App.pill("primary", "In progress") : App.pill("neutral", "Ended"));

    var meta = $("meta"); App.clear(meta);
    [["Subject", s.subject], ["Section", s.section],
     ["Class time", s.class_start || s.class_end ? (s.class_start || "") + (s.class_end ? " - " + s.class_end : "") : ""],
     ["Started", App.formatDateTime(s.started_at)], ["Ended", s.ended_at ? App.formatDateTime(s.ended_at) : ""], ["Started by", s.started_by]]
      .forEach(function (x) {
        if (!x[1]) return;
        meta.appendChild(el("div", null, el("dt", null, x[0]), el("dd", null, x[1])));
      });
  }

  function renderRoster() {
    var rows = $("rows"), state = $("state"), text = $("rq").value.trim().toLowerCase(), f = $("rs").value;
    App.clear(rows); App.clear(state);
    var list = roster.filter(function (r) {
      if (f && r.status !== f) return false;
      return !text || (r.name || "").toLowerCase().indexOf(text) >= 0 || String(r.roll_no || "").toLowerCase().indexOf(text) >= 0 || String(r.enrollment_no || "").toLowerCase().indexOf(text) >= 0;
    });
    if (!list.length) {
      state.appendChild(App.empty({ icon: "users", title: roster.length ? "No matching students" : "No students in this session", text: roster.length ? "Change the search or status filter." : null }));
      return;
    }
    list.forEach(function (r) {
      var present = r.status === "present";
      var photoCell = r.photo_url
        ? el("button", { type: "button", class: "thumb-btn", "aria-label": "View photo of " + r.name, onclick: function () { App.photo(r.photo_url, r.name); } },
            el("img", { class: "thumb", src: r.photo_url, alt: "", loading: "lazy" }))
        : el("span", { class: "muted" }, "-");
      rows.appendChild(el("tr", null,
        el("td", { class: "td-main" }, el("div", null, el("div", { class: "cell-title" }, r.name), r.enrollment_no ? el("div", { class: "cell-sub" }, r.enrollment_no) : null)),
        el("td", { "data-label": "Roll no" }, r.roll_no || "-"),
        el("td", { "data-label": "Status" }, present ? App.pill("success", "Present") : App.pill("error", "Absent")),
        el("td", { "data-label": "Time", class: "num" }, present && r.time ? App.formatTime(r.time) : "-"),
        el("td", { "data-label": "Method" }, present && r.method ? (r.method === "nfc" ? "NFC card" : "Manual") : "-"),
        el("td", { "data-label": "Photo" }, photoCell)));
    });
  }

  $("pdf-btn").addEventListener("click", function () {
    var btn = $("pdf-btn"), done = App.busy(btn, "Generating");
    App.api("/api/sessions/" + encodeURIComponent(sid) + "/report", { method: "POST" }).then(function (r) {
      done();
      var rep = r.report || {};
      var d = App.dialog({ title: "PDF report ready" });
      d.body.appendChild(el("p", null, rep.filename || "The report was generated."));
      d.foot.appendChild(el("button", { type: "button", class: "btn btn-secondary", onclick: d.close }, "Close"));
      if (rep.url) d.foot.appendChild(el("a", { class: "btn btn-primary", href: rep.url, onclick: d.close }, icon("download", 16), "Download PDF"));
    }, function (e) { done(); App.toast(e.message, "error"); });
  });

  $("rq").addEventListener("input", App.debounce(renderRoster, 150));
  $("rs").addEventListener("change", renderRoster);

  App.api("/api/sessions/" + encodeURIComponent(sid)).then(function (d) {
    roster = d.roster || [];
    renderMeta(d.session || {}, d.stats || { total: roster.length, present: 0, absent: 0, percent: 0 });
    $("body").hidden = false;
    renderRoster();
  }, fail);
})();
