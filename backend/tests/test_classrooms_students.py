from conftest import register_and_login, add_student


# ---------------- Classrooms ----------------

def test_create_and_list_classrooms(client, auth):
    client.post("/api/classes", json={"name": "  Lop A  "}, headers=auth)
    r = client.get("/api/classes", headers=auth)
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["name"] == "Lop A"
    assert data[0]["student_count"] == 0


def test_create_classroom_empty_name(client, auth):
    assert client.post("/api/classes", json={"name": ""}, headers=auth).status_code == 422


def test_classroom_isolation_between_teachers(client, auth, classroom):
    other = register_and_login(client, email="other@example.com")
    cid = classroom["id"]
    assert client.get(f"/api/classes/{cid}", headers=other).status_code == 404
    assert client.put(f"/api/classes/{cid}", json={"name": "hack"}, headers=other).status_code == 404
    assert client.delete(f"/api/classes/{cid}", headers=other).status_code == 404
    assert client.get(f"/api/classes/{cid}/students", headers=other).status_code == 404
    assert client.get("/api/classes", headers=other).json() == []


def test_update_classroom_name(client, auth, classroom):
    r = client.put(f"/api/classes/{classroom['id']}", json={"name": "Lop Moi"}, headers=auth)
    assert r.status_code == 200
    assert r.json()["name"] == "Lop Moi"


def test_update_classroom_keeps_revenue_fields(client, auth, classroom):
    """After renaming, response should still report the real active/total revenue."""
    cid = classroom["id"]
    s = add_student(client, auth, cid, "An", 100000)
    client.post(f"/api/classes/{cid}/sessions",
                json={"session_date": "2026-11-01", "present_student_ids": [s["id"]]}, headers=auth)
    r = client.put(f"/api/classes/{cid}", json={"name": "Renamed"}, headers=auth)
    assert r.json()["total_revenue"] == 100000


def test_delete_classroom_cascades(client, auth, classroom):
    cid = classroom["id"]
    s = add_student(client, auth, cid, "An", 100)
    client.post(f"/api/classes/{cid}/sessions",
                json={"session_date": "2026-11-01", "present_student_ids": [s["id"]]}, headers=auth)
    assert client.delete(f"/api/classes/{cid}", headers=auth).status_code == 204
    assert client.get(f"/api/classes/{cid}", headers=auth).status_code == 404
    assert client.get("/api/classes", headers=auth).json() == []


def test_classroom_detail_stats(client, auth, classroom):
    cid = classroom["id"]
    a = add_student(client, auth, cid, "An", 100)
    b = add_student(client, auth, cid, "Binh", 200)
    client.post(f"/api/classes/{cid}/sessions",
                json={"session_date": "2026-11-01", "present_student_ids": [a["id"], b["id"]]}, headers=auth)
    client.post(f"/api/classes/{cid}/sessions",
                json={"session_date": "2026-11-02", "present_student_ids": [a["id"]]}, headers=auth)
    d = client.get(f"/api/classes/{cid}", headers=auth).json()
    assert d["student_count"] == 2
    assert d["session_count"] == 2
    assert d["total_revenue"] == 400
    assert d["active_revenue"] == 400
    assert d["average_attendance"] == 1.5


# ---------------- Students ----------------

def test_add_and_list_students(client, auth, classroom):
    cid = classroom["id"]
    r = client.post(f"/api/classes/{cid}/students", json={
        "name": "  Nguyen An ", "price_per_session": 150000,
        "school_class": " 9A ", "parent_phone": " 0909 ", "notes": "  hay quen  "}, headers=auth)
    assert r.status_code == 201
    st = r.json()
    assert st["name"] == "Nguyen An"
    assert st["school_class"] == "9A"
    assert st["parent_phone"] == "0909"
    assert st["notes"] == "hay quen"
    assert len(client.get(f"/api/classes/{cid}/students", headers=auth).json()) == 1


def test_add_student_negative_price(client, auth, classroom):
    r = client.post(f"/api/classes/{classroom['id']}/students",
                    json={"name": "X", "price_per_session": -1}, headers=auth)
    assert r.status_code == 422


def test_add_student_whitespace_name(client, auth, classroom):
    r = client.post(f"/api/classes/{classroom['id']}/students",
                    json={"name": "   ", "price_per_session": 1}, headers=auth)
    assert r.status_code == 400


def test_add_student_duplicate_name_case_insensitive(client, auth, classroom):
    cid = classroom["id"]
    add_student(client, auth, cid, "Nguyen An", 1)
    r = client.post(f"/api/classes/{cid}/students", json={"name": "nguyen an", "price_per_session": 1}, headers=auth)
    assert r.status_code == 400


def test_update_student(client, auth, classroom):
    cid = classroom["id"]
    s = add_student(client, auth, cid, "An", 1)
    r = client.put(f"/api/classes/{cid}/students/{s['id']}",
                   json={"name": "An Moi", "price_per_session": 5}, headers=auth)
    assert r.status_code == 200
    assert r.json()["name"] == "An Moi"
    assert r.json()["price_per_session"] == 5


def test_update_student_duplicate_name(client, auth, classroom):
    cid = classroom["id"]
    add_student(client, auth, cid, "An", 1)
    b = add_student(client, auth, cid, "Binh", 1)
    r = client.put(f"/api/classes/{cid}/students/{b['id']}", json={"name": "AN"}, headers=auth)
    assert r.status_code == 400


def test_update_student_rename_to_same_name_ok(client, auth, classroom):
    cid = classroom["id"]
    a = add_student(client, auth, cid, "An", 1)
    r = client.put(f"/api/classes/{cid}/students/{a['id']}", json={"name": "an"}, headers=auth)
    assert r.status_code == 200


def test_update_student_not_found(client, auth, classroom):
    r = client.put(f"/api/classes/{classroom['id']}/students/nope", json={"name": "x"}, headers=auth)
    assert r.status_code == 404


def test_update_student_notes_all_methods(client, auth, classroom):
    cid = classroom["id"]
    s = add_student(client, auth, cid, "An", 1)
    for method in ("put", "post", "patch"):
        r = getattr(client, method)(f"/api/classes/{cid}/students/{s['id']}/notes",
                                    json={"notes": f" {method} "}, headers=auth)
        assert r.status_code == 200
        assert r.json()["notes"] == method
    r = client.put(f"/api/classes/{cid}/students/{s['id']}/notes", json={"notes": ""}, headers=auth)
    assert r.json()["notes"] is None


def test_delete_student(client, auth, classroom):
    cid = classroom["id"]
    s = add_student(client, auth, cid, "An", 1)
    assert client.delete(f"/api/classes/{cid}/students/{s['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/classes/{cid}/students", headers=auth).json() == []
    assert client.delete(f"/api/classes/{cid}/students/{s['id']}", headers=auth).status_code == 404


def test_delete_student_keeps_attendance_history(client, auth, classroom):
    """Records keep student_name_snapshot and FK is ondelete=SET NULL, so history should survive."""
    cid = classroom["id"]
    a = add_student(client, auth, cid, "An", 100)
    b = add_student(client, auth, cid, "Binh", 200)
    client.post(f"/api/classes/{cid}/sessions",
                json={"session_date": "2026-11-01", "present_student_ids": [a["id"], b["id"]]}, headers=auth)
    client.delete(f"/api/classes/{cid}/students/{a['id']}", headers=auth)
    sessions = client.get(f"/api/classes/{cid}/sessions", headers=auth).json()
    assert len(sessions[0]["records"]) == 2, "Record of deleted student was removed from history"
