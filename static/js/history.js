/* History list with filters. */
(function () {
  "use strict";
  var el = App.el, icon = App.icon;
  var $ = function (id) { return document.getElementById(id); };
  var q = $("q"), section = $("section"), from = $("from"), to = $("to");
  var rows = $("rows"), state = $("state"), count = $("count"), seq = 0;

  function load() {
    var mine = ++seq, p = new URLSearchParams();
    if (q.value.trim()) p.set("q", q.value.trim());
    if (section.value) p.set("section", section.value);
    if (from.value) p.set("from", from.value);
    if (to.value) p.set("to", to.value);
    App.api("/api/sessions?" + p.toString()).then(function (d) { if (mine === seq) render(d.sessions || []); }, function (e) {
      if (mine !== seq) return;
      App.clear(rows);
      App.clear(state).appendChild(App.errorAlert(e.message));
      count.textContent = "Could not load sessions";
    });
  }

  function render(list) {
    App.clear(rows); App.clear(state);
    count.textContent = list.length + (list.length === 1 ? " session" : " sessions");
    if (!list.length) {
      var filtered = q.value || section.value || from.value || to.value;
      state.appendChild(App.empty({
        icon: "history", title: filtered ? "No sessions match these filters" : "No sessions yet",
        text: filtered ? "Widen the date range or clear the filters." : "Sessions appear here after you run one.",
        action: filtered ? null : el("a", { class: "btn btn-primary", href: "/session/new" }, icon("play", 16), "Start session")
      }));
      return;
    }
    list.forEach(function (s) {
      var st = s.stats || {}, url = "/history/" + encodeURIComponent(s.session_id);
      rows.appendChild(el("tr", null,
        el("td", { class: "td-main" }, el("div", null,
          el("a", { class: "cell-title", href: url }, s.subject || "Untitled session"),
          s.status === "active" ? el("div", null, App.pill("primary", "In progress")) : null)),
        el("td", { "data-label": "Section" }, s.section || "-"),
        el("td", { "data-label": "Date" }, el("span", { class: "nowrap" }, App.formatDateTime(s.started_at))),
        el("td", { class: "col-num", "data-label": "Present" }, String(st.present || 0)),
        el("td", { class: "col-num", "data-label": "Absent" }, String(st.absent || 0)),
        el("td", { "data-label": "Attendance" }, App.percentCell(st)),
        el("td", { class: "col-actions" }, el("a", { class: "btn btn-secondary btn-sm", href: url, "aria-label": "Open " + (s.subject || "session") }, "Details", icon("chevron-right", 14)))));
    });
  }

  App.api("/api/sections").then(function (d) { App.fillSections(section, d.sections, ""); }, function () {});
  q.addEventListener("input", App.debounce(load, 250));
  [section, from, to].forEach(function (n) { n.addEventListener("change", load); });
  $("filters").addEventListener("submit", function (e) { e.preventDefault(); });
  $("reset").addEventListener("click", function () { q.value = ""; section.value = ""; from.value = ""; to.value = ""; load(); });
  load();
})();
