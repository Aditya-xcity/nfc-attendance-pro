/* Reports: list, download, delete. */
(function () {
  "use strict";
  var el = App.el, icon = App.icon;
  var rows = document.getElementById("rows"), state = document.getElementById("state");

  function load() {
    App.api("/api/reports").then(function (d) { render(d.reports || []); }, function (e) {
      App.clear(rows);
      App.clear(state).appendChild(App.errorAlert(e.message));
    });
  }

  function render(list) {
    App.clear(rows); App.clear(state);
    if (!list.length) {
      state.appendChild(App.empty({ icon: "file-text", title: "No reports yet", text: "PDF reports are created when a session ends or from a session's detail page. Excel exports appear here once generated.",
        action: el("a", { class: "btn btn-secondary", href: "/history" }, "Go to history") }));
      return;
    }
    list.forEach(function (r) {
      var pdf = r.type === "PDF";
      rows.appendChild(el("tr", null,
        el("td", { class: "td-main" }, el("span", { class: "row" }, icon(pdf ? "file-text" : "file-spreadsheet", 18), el("span", { class: "cell-title filename" }, r.filename))),
        el("td", { "data-label": "Type" }, App.pill(pdf ? "primary" : "success", r.type)),
        el("td", { class: "col-num", "data-label": "Size" }, App.formatSize(r.size)),
        el("td", { "data-label": "Created" }, el("span", { class: "nowrap" }, App.formatDateTime(r.modified))),
        el("td", { class: "col-actions" }, el("div", { class: "cell-actions" },
          el("a", { class: "btn btn-secondary btn-sm", href: r.url, "aria-label": "Download " + r.filename }, icon("download", 14), el("span", { class: "btn-label" }, "Download")),
          el("button", { type: "button", class: "btn btn-ghost btn-sm btn-link-danger", "aria-label": "Delete " + r.filename, onclick: function () { remove(r); } }, icon("trash-2", 14), el("span", { class: "btn-label" }, "Delete"))))));
    });
  }

  function remove(r) {
    App.confirm({ title: "Delete this report?", message: r.filename + " will be removed. Attendance data is not affected and the report can be generated again.", confirmLabel: "Delete", danger: true }).then(function (ok) {
      if (!ok) return;
      App.api("/api/reports/" + encodeURIComponent(r.filename), { method: "DELETE" }).then(function () {
        App.toast("Report deleted.", "success"); load();
      }, function (e) { App.toast(e.message, "error"); });
    });
  }

  document.getElementById("refresh").addEventListener("click", load);
  load();
})();
