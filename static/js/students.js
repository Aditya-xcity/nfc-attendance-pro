/* Students page: list, filter, edit dialog, archive/restore, import. */
(function () {
  "use strict";
  var el = App.el, icon = App.icon;
  var q = document.getElementById("q"), section = document.getElementById("section"), inactive = document.getElementById("inactive");
  var rows = document.getElementById("rows"), state = document.getElementById("state"), count = document.getElementById("count");
  var seq = 0;

  function load() {
    var mine = ++seq;
    var params = new URLSearchParams();
    if (q.value.trim()) params.set("q", q.value.trim());
    if (section.value) params.set("section", section.value);
    params.set("include_inactive", inactive.checked ? "1" : "0");
    App.api("/api/students?" + params.toString()).then(function (d) {
      if (mine === seq) render(d.students || []);
    }, function (err) {
      if (mine !== seq) return;
      App.clear(rows);
      App.clear(state).appendChild(App.errorAlert(err.message));
      count.textContent = "Could not load students";
    });
  }

  function render(list) {
    App.clear(rows); App.clear(state);
    var active = list.filter(function (s) { return s.active; }).length;
    count.textContent = list.length + (list.length === 1 ? " student" : " students") + (inactive.checked ? " (" + active + " active)" : "");
    if (!list.length) {
      var filtered = q.value || section.value;
      state.appendChild(App.empty({
        icon: "users", title: filtered ? "No matching students" : "No students yet",
        text: filtered ? "Try a different search or section." : "Add a student and register their NFC card, or import a spreadsheet.",
        action: filtered ? null : el("a", { class: "btn btn-primary", href: "/students/new" }, icon("user-plus", 16), "Add student")
      }));
      return;
    }
    list.forEach(function (s) {
      var tr = el("tr", { class: s.active ? "" : "is-inactive" },
        el("td", { class: "td-main" }, el("div", null, el("div", { class: "cell-title" }, s.name), s.enrollment_no ? el("div", { class: "cell-sub" }, s.enrollment_no) : null)),
        el("td", { "data-label": "Roll no" }, s.roll_no || "-"),
        el("td", { "data-label": "Section" }, s.section || "-"),
        el("td", { "data-label": "Subject" }, s.subject || "-"),
        el("td", { "data-label": "NFC UID" }, el("span", { class: "mono" }, s.nfc_uid || "-")),
        el("td", { "data-label": "Status" }, s.active ? App.pill("success", "Active") : App.pill("neutral", "Archived")),
        el("td", { class: "col-actions" }, el("div", { class: "cell-actions" },
          el("button", { type: "button", class: "btn btn-secondary btn-sm", "aria-label": "Edit " + s.name, onclick: function () { edit(s); } }, icon("pencil", 14), "Edit"),
          s.active
            ? el("button", { type: "button", class: "btn btn-ghost btn-sm", "aria-label": "Archive " + s.name, onclick: function () { archive(s); } }, icon("archive", 14), "Archive")
            : el("button", { type: "button", class: "btn btn-ghost btn-sm", "aria-label": "Restore " + s.name, onclick: function () { restore(s); } }, icon("rotate-ccw", 14), "Restore"))));
      rows.appendChild(tr);
    });
  }

  function archive(s) {
    App.confirm({ title: "Archive " + s.name + "?", message: "The student is hidden from new sessions. Past attendance is kept and the student can be restored later.", confirmLabel: "Archive", danger: true }).then(function (ok) {
      if (!ok) return;
      App.api("/api/students/" + encodeURIComponent(s.student_id), { method: "DELETE" }).then(function () {
        App.toast(s.name + " archived.", "success"); load();
      }, function (e) { App.toast(e.message, "error"); });
    });
  }
  function restore(s) {
    App.api("/api/students/" + encodeURIComponent(s.student_id) + "/restore", { method: "POST" }).then(function () {
      App.toast(s.name + " restored.", "success"); load();
    }, function (e) { App.toast(e.message, "error"); });
  }

  function field(id, label, value, opts) {
    opts = opts || {};
    return el("div", { class: "field" + (opts.wide ? " span-2" : "") },
      el("label", { for: id }, label, opts.required ? el("span", { class: "req", "aria-hidden": "true" }, "*") : null),
      el("input", { class: "input", id: id, name: id, value: value || "", required: !!opts.required, autocomplete: "off", spellcheck: "false" }),
      opts.hint ? el("span", { class: "hint" }, opts.hint) : null);
  }

  function edit(s) {
    var d = App.dialog({ title: "Edit student", className: "dialog-wide" });
    var err = el("div", { class: "alert alert-error hidden", role: "alert" });
    var form = el("form", { id: "edit-form", novalidate: true, class: "form-grid" },
      field("e-name", "Name", s.name, { required: true }),
      field("e-enrollment", "Enrollment no", s.enrollment_no),
      field("e-roll", "Roll no", s.roll_no),
      field("e-section", "Section", s.section, { required: true }),
      field("e-subject", "Subject", s.subject),
      field("e-uid", "NFC UID", s.nfc_uid, { required: true, hint: "Hex value printed by the reader. Changing it replaces the registered card." }));
    d.body.appendChild(err); d.body.appendChild(form);
    var save = el("button", { type: "submit", class: "btn btn-primary", form: "edit-form" }, "Save changes");
    d.foot.appendChild(el("button", { type: "button", class: "btn btn-secondary", onclick: d.close }, "Cancel"));
    d.foot.appendChild(save);
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var v = function (id) { return document.getElementById(id).value.trim(); };
      var body = { name: v("e-name"), enrollment_no: v("e-enrollment"), roll_no: v("e-roll"), section: v("e-section"), subject: v("e-subject"), nfc_uid: v("e-uid").toUpperCase() };
      var bad = !body.name ? "e-name" : !body.section ? "e-section" : !body.nfc_uid ? "e-uid" : null;
      if (bad) { showErr("Name, section and NFC UID are required."); document.getElementById(bad).focus(); return; }
      var done = App.busy(save, "Saving");
      App.api("/api/students/" + encodeURIComponent(s.student_id), { method: "PUT", body: body }).then(function () {
        d.close(); App.toast("Changes saved.", "success"); loadSections(); load();
      }, function (e) { done(); showErr(e.message); });
    });
    function showErr(m) { App.clear(err); err.appendChild(icon("circle-x", 18)); err.appendChild(el("span", null, m)); err.classList.remove("hidden"); }
    document.getElementById("e-name").focus();
  }

  /* Import */
  var fileInput = document.getElementById("import-file");
  document.getElementById("import-btn").addEventListener("click", function () { fileInput.click(); });
  fileInput.addEventListener("change", function () {
    var f = fileInput.files[0];
    if (!f) return;
    if (!/\.xlsx$/i.test(f.name)) { App.toast("Choose an .xlsx file.", "error"); fileInput.value = ""; return; }
    var fd = new FormData(); fd.append("file", f);
    App.toast("Importing " + f.name, "info");
    App.api("/api/students/import", { method: "POST", body: fd }).then(function (r) {
      fileInput.value = "";
      showImportResult(r); loadSections(); load();
    }, function (e) { fileInput.value = ""; App.toast(e.message, "error"); });
  });
  function showImportResult(r) {
    var errs = r.errors || [];
    var d = App.dialog({ title: "Import finished", className: "dialog-wide" });
    d.body.appendChild(el("p", null, (r.added || 0) + " added, " + (r.skipped || 0) + " skipped."));
    if (errs.length) {
      d.body.appendChild(el("p", { class: "small muted" }, "Rows that could not be imported:"));
      d.body.appendChild(el("ul", null, errs.slice(0, 50).map(function (x) { return el("li", { class: "small" }, "Row " + x.row + ": " + x.error); })));
      if (errs.length > 50) d.body.appendChild(el("p", { class: "small muted" }, "and " + (errs.length - 50) + " more."));
    }
    d.foot.appendChild(el("button", { type: "button", class: "btn btn-primary", onclick: d.close }, "Done"));
  }

  function loadSections() {
    App.api("/api/sections").then(function (d) { App.fillSections(section, d.sections, section.value); }, function () {});
  }

  q.addEventListener("input", App.debounce(load, 250));
  section.addEventListener("change", load);
  inactive.addEventListener("change", load);
  loadSections(); load();
})();
