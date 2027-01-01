/* Add-student form with card scanning. */
(function () {
  "use strict";
  var el = App.el, icon = App.icon;
  var $ = function (id) { return document.getElementById(id); };
  var form = $("form"), uid = $("nfc_uid"), scanBtn = $("scan-btn"), saveBtn = $("save-btn"), formErr = $("form-error");

  // Prefill from ?uid=
  var pre = new URLSearchParams(location.search).get("uid");
  if (pre) uid.value = pre.trim().toUpperCase();

  App.api("/api/sections").then(function (d) {
    var dl = $("sections");
    (d.sections || []).forEach(function (s) { dl.appendChild(el("option", { value: s })); });
  }, function () {});

  function setErr(id, msg) {
    var span = $(id + "-err"), input = $(id === "uid" ? "nfc_uid" : id);
    if (!span) return;
    span.textContent = msg || "";
    span.classList.toggle("hidden", !msg);
    if (msg) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
  }
  function showFormError(msg) {
    App.clear(formErr);
    if (msg) { formErr.appendChild(icon("circle-x", 18)); formErr.appendChild(el("span", null, msg)); }
    formErr.classList.toggle("hidden", !msg);
  }

  scanBtn.addEventListener("click", function () {
    setErr("uid", "");
    var done = App.busy(scanBtn, "Waiting for card");
    uid.disabled = true;
    var status = $("uid-hint");
    var prev = status.textContent;
    status.textContent = "Tap the card on the reader now.";
    App.api("/api/students/scan-uid", { method: "POST" }).then(function (r) {
      uid.value = String(r.uid || "").toUpperCase();
      status.textContent = "Card read. Check the UID and save.";
      App.toast("Card detected.", "success");
    }, function (e) {
      status.textContent = prev;
      var msg = e.status === 408 ? "No card detected. Hold the card flat against the reader and try again."
        : e.status === 409 ? e.message
        : e.message || "Could not read the card.";
      setErr("uid", msg);
    }).then(function () { done(); uid.disabled = false; uid.focus(); });
  });

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    showFormError("");
    var body = {
      name: $("name").value.trim(), enrollment_no: $("enrollment_no").value.trim(), roll_no: $("roll_no").value.trim(),
      section: $("section").value.trim(), subject: $("subject").value.trim(), nfc_uid: uid.value.trim().toUpperCase().replace(/\s+/g, "")
    };
    var firstBad = null;
    function need(id, key, msg) { var bad = !body[key]; setErr(id, bad ? msg : ""); if (bad && !firstBad) firstBad = $(id === "uid" ? "nfc_uid" : id); }
    need("name", "name", "Enter the student's name.");
    need("section", "section", "Enter a section.");
    need("uid", "nfc_uid", "Scan or enter the card UID.");
    if (body.nfc_uid && !/^[0-9A-F]+$/.test(body.nfc_uid)) { setErr("uid", "UID must contain only hex characters (0-9, A-F)."); firstBad = firstBad || uid; }
    if (firstBad) { firstBad.focus(); return; }
    var done = App.busy(saveBtn, "Saving");
    App.api("/api/students", { method: "POST", body: body }).then(function () {
      location.href = "/students";
    }, function (e) {
      done();
      if (e.status === 409 && /uid|card/i.test(e.message)) { setErr("uid", e.message); uid.focus(); }
      else showFormError(e.message);
    });
  });
})();
