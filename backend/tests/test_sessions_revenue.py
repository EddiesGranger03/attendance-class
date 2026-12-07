from conftest import register_and_login, add_student


def _setup(client, auth, cid):
    a = add_student(client, auth, cid, "An", 100000)
    b = add_student(client, auth, cid, "Binh", 150000)
    return a, b


def _record(client, auth, cid, day, present, **extra):
    return client.post(f"/api/classes/{cid}/sessions",
                       json={"session_date": day, "present_student_ids": present, **extra}, headers=auth)


# ---------------- Sessions ----------------

def test_record_session_computes_total_and_notes(client, auth, classroom):
    cid = classroom["id"]
    a, b = _setup(client, auth, cid)
    r = _record(client, auth, cid, "2026-11-03", [a["id"], b["id"]],
                student_notes={a["id"]: "  di tre ", b["id"]: "   "})
    assert r.status_code == 201
    s = r.json()
    assert s["total_amount"] == 250000
    assert s["present_count"] == 2
    notes = {rec["student_id"]: rec["note"] for rec in s["records"]}
    assert notes[a["id"]] == "di tre"
    assert notes[b["id"]] is None


def test_record_session_price_snapshot(client, auth, classroom):
    cid = classroom["id"]
    a, _ = _setup(client, auth, cid)
    _record(client, auth, cid, "2026-11-03", [a["id"]])
    client.put(f"/api/classes/{cid}/students/{a['id']}", json={"price_per_session": 999}, headers=auth)
    s = client.get(f"/api/classes/{cid}/sessions", headers=auth).json()[0]
    assert s["total_amount"] == 100000
    rec = next(r for r in s["records"] if r["student_id"] == a["id"])
    assert rec["price_snapshot"] == 100000


def test_record_session_no_students(client, auth, classroom):
    r = _record(client, auth, classroom["id"], "2026-11-03", [])
    assert r.status_code == 400


def test_all_absent_requires_reason(client, auth, classroom):
    cid = classroom["id"]
    _setup(client, auth, cid)
    assert _record(client, auth, cid, "2026-11-03", []).status_code == 422
    r = _record(client, auth, cid, "2026-11-03", [], absence_reason="Nghi le")
    assert r.status_code == 201
    assert r.json()["total_amount"] == 0
    assert r.json()["absence_reason"] == "Nghi le"


def test_unknown_student_id_does_not_bypass_absence_reason(client, auth, classroom):
    """present_student_ids with only foreign/unknown IDs => nobody actually present => reason should be required."""
    cid = classroom["id"]
    _setup(client, auth, cid)
    r = _record(client, auth, cid, "2026-11-03", ["not-a-real-id"])
    assert r.status_code == 422, f"Saved session with 0 present and no reason: {r.json()}"


def test_record_same_date_replaces(client, auth, classroom):
    cid = classroom["id"]
    a, b = _setup(client, auth, cid)
    _record(client, auth, cid, "2026-11-03", [a["id"]])
    _record(client, auth, cid, "2026-11-03", [a["id"], b["id"]])
    sessions = client.get(f"/api/classes/{cid}/sessions", headers=auth).json()
    assert len(sessions) == 1
    assert sessions[0]["total_amount"] == 250000


def test_daily_status(client, auth, classroom):
    cid = classroom["id"]
    a, b = _setup(client, auth, cid)
    r = client.get(f"/api/classes/{cid}/daily/2026-11-03", headers=auth).json()
    assert r["has_saved_session"] is False
    _record(client, auth, cid, "2026-11-03", [a["id"]], student_notes={b["id"]: "om"})
    r = client.get(f"/api/classes/{cid}/daily/2026-11-03", headers=auth).json()
    assert r["has_saved_session"] is True
    assert r["present_student_ids"] == [a["id"]]
    assert r["student_notes"] == {b["id"]: "om"}
    assert r["total_amount"] == 100000


def test_daily_status_invalid_date(client, auth, classroom):
    assert client.get(f"/api/classes/{classroom['id']}/daily/not-a-date", headers=auth).status_code == 422


def test_delete_session(client, auth, classroom):
    cid = classroom["id"]
    a, _ = _setup(client, auth, cid)
    sid = _record(client, auth, cid, "2026-11-03", [a["id"]]).json()["id"]
    assert client.delete(f"/api/classes/{cid}/sessions/{sid}", headers=auth).status_code == 204
    assert client.get(f"/api/classes/{cid}/sessions", headers=auth).json() == []
    assert client.delete(f"/api/classes/{cid}/sessions/{sid}", headers=auth).status_code == 404


def test_sessions_ordered_desc(client, auth, classroom):
    cid = classroom["id"]
    a, _ = _setup(client, auth, cid)
    for d in ("2026-11-01", "2026-11-05", "2026-11-03"):
        _record(client, auth, cid, d, [a["id"]])
    dates = [s["session_date"] for s in client.get(f"/api/classes/{cid}/sessions", headers=auth).json()]
    assert dates == ["2026-11-05", "2026-11-03", "2026-11-01"]


def test_sessions_other_teacher_forbidden(client, auth, classroom):
    other = register_and_login(client, email="o@example.com")
    assert client.get(f"/api/classes/{classroom['id']}/sessions", headers=other).status_code == 404


# ---------------- Revenue periods ----------------

def test_close_period_and_status(client, auth, classroom):
    cid = classroom["id"]
    a, b = _setup(client, auth, cid)
    _record(client, auth, cid, "2026-10-05", [a["id"], b["id"]])
    _record(client, auth, cid, "2026-10-20", [a["id"]])

    st = client.get(f"/api/classes/{cid}/revenue-status", headers=auth).json()
    assert st["current_active_revenue"] == 350000
    assert st["current_active_session_count"] == 2
    assert st["earliest_unsettled_date"] == "2026-10-05"
    assert st["latest_unsettled_date"] == "2026-10-20"

    r = client.post(f"/api/classes/{cid}/revenue-periods/close", json={}, headers=auth)
    assert r.status_code == 201
    p = r.json()
    assert p["period_name"] == "Kỳ Tháng 10/2026"
    assert p["total_revenue"] == 350000
    assert p["session_count"] == 2
    assert p["total_present"] == 3

    st = client.get(f"/api/classes/{cid}/revenue-status", headers=auth).json()
    assert st["current_active_revenue"] == 0
    assert st["total_historical_revenue"] == 350000
    assert st["needs_settlement"] is False

    unsettled = client.get(f"/api/classes/{cid}/sessions?unsettled_only=true", headers=auth).json()
    assert unsettled == []
    by_period = client.get(f"/api/classes/{cid}/sessions?period_id={p['id']}", headers=auth).json()
    assert len(by_period) == 2


def test_close_period_custom_name(client, auth, classroom):
    cid = classroom["id"]
    a, _ = _setup(client, auth, cid)
    _record(client, auth, cid, "2026-10-05", [a["id"]])
    r = client.post(f"/api/classes/{cid}/revenue-periods/close",
                    json={"period_name": "  Ky 1 ", "notes": "ok"}, headers=auth)
    assert r.json()["period_name"] == "Ky 1"
    assert r.json()["notes"] == "ok"


def test_close_period_nothing_to_close(client, auth, classroom):
    r = client.post(f"/api/classes/{classroom['id']}/revenue-periods/close", json={}, headers=auth)
    assert r.status_code == 400


def test_period_list_detail_and_reopen(client, auth, classroom):
    cid = classroom["id"]
    a, _ = _setup(client, auth, cid)
    _record(client, auth, cid, "2026-10-05", [a["id"]])
    pid = client.post(f"/api/classes/{cid}/revenue-periods/close", json={}, headers=auth).json()["id"]

    periods = client.get(f"/api/classes/{cid}/revenue-periods", headers=auth).json()
    assert [p["id"] for p in periods] == [pid]

    detail = client.get(f"/api/classes/{cid}/revenue-periods/{pid}", headers=auth).json()
    assert len(detail["sessions"]) == 1
    assert detail["sessions"][0]["is_settled"] is True

    r = client.post(f"/api/classes/{cid}/revenue-periods/{pid}/reopen", headers=auth)
    assert r.status_code == 200
    assert r.json()["reopened_session_count"] == 1
    assert client.get(f"/api/classes/{cid}/revenue-periods", headers=auth).json() == []
    st = client.get(f"/api/classes/{cid}/revenue-status", headers=auth).json()
    assert st["current_active_revenue"] == 100000


def test_period_not_found(client, auth, classroom):
    cid = classroom["id"]
    assert client.get(f"/api/classes/{cid}/revenue-periods/nope", headers=auth).status_code == 404
    assert client.post(f"/api/classes/{cid}/revenue-periods/nope/reopen", headers=auth).status_code == 404


def test_rerecord_settled_date_keeps_period_consistent(client, auth, classroom):
    """Re-saving attendance for a date that is already settled must not silently break the closed period."""
    cid = classroom["id"]
    a, b = _setup(client, auth, cid)
    _record(client, auth, cid, "2026-10-05", [a["id"]])
    pid = client.post(f"/api/classes/{cid}/revenue-periods/close", json={}, headers=auth).json()["id"]

    r = _record(client, auth, cid, "2026-10-05", [a["id"], b["id"]])
    detail = client.get(f"/api/classes/{cid}/revenue-periods/{pid}", headers=auth).json()
    sum_sessions = sum(s["total_amount"] for s in detail["sessions"])
    assert r.status_code >= 400 or sum_sessions == detail["total_revenue"], (
        f"Period total_revenue={detail['total_revenue']} but its sessions now sum to {sum_sessions} "
        f"({len(detail['sessions'])} sessions); re-record returned {r.status_code}")
