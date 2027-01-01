"""Synthetic demo data. Every name, section and UID here is invented."""

SECTIONS = ("DEMO-A", "DEMO-B")
PER_SECTION = 8
SUBJECT = "Demo Subject"
UNREGISTERED_UID = "DEMOFFFF"


def _roster():
    for i in range(1, PER_SECTION * len(SECTIONS) + 1):
        yield {
            "name": f"Demo Student {i:02d}",
            "enrollment_no": f"DEMO-ENR-{i:04d}",
            "roll_no": str((i - 1) % PER_SECTION + 1),
            "section": SECTIONS[(i - 1) // PER_SECTION],
            "subject": SUBJECT,
            "nfc_uid": f"DEMO{i:04d}",
        }


def seed(store):
    """Idempotent: creates the synthetic students and the demo admin if absent."""
    existing = {s["nfc_uid"] for s in store.list_students(include_inactive=True)}
    for fields in _roster():
        if fields["nfc_uid"] not in existing:
            store.add_student(**fields)
    try:
        store.add_admin("demo", "demo-pass")
    except ValueError:
        pass  # already exists


def cards(store, section=None):
    """Cards for the demo panel. With `section`, other sections' cards are flagged."""
    synthetic = {f["nfc_uid"] for f in _roster()}
    out = []
    for s in store.list_students():
        if s["nfc_uid"] not in synthetic:
            continue
        note = f"Section {s['section']}"
        if section and s["section"] != section:
            note = f"Other section ({s['section']}): should be rejected for {section}"
        out.append({"uid": s["nfc_uid"], "name": s["name"], "student_id": s["student_id"], "note": note})
    out.append({"uid": UNREGISTERED_UID, "name": "Unregistered card", "student_id": None,
                "note": "Not registered to any student"})
    return out
