import asyncio
from datetime import date

from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool

from conftest import add_student


def _make_sessions(client, auth, class_id, student_ids, n):
    for d in range(1, n + 1):
        r = client.post(f"/api/classes/{class_id}/sessions",
                        json={"session_date": f"2026-10-{d:02d}", "present_student_ids": student_ids[:1]},
                        headers=auth)
        assert r.status_code == 201, r.text


def test_classes_list_stats_for_multiple_classes(client, auth):
    expected = {}
    for i, (n_students, n_sessions) in enumerate([(2, 3), (1, 0), (3, 1)]):
        c = client.post("/api/classes", json={"name": f"L{i}"}, headers=auth).json()
        ids = [add_student(client, auth, c["id"], f"S{i}-{k}", 100000)["id"] for k in range(n_students)]
        if n_sessions:
            _make_sessions(client, auth, c["id"], ids, n_sessions)
        expected[c["id"]] = (n_students, n_sessions, 100000.0 * n_sessions)
    rows = client.get("/api/classes", headers=auth).json()
    assert len(rows) == 3
    for row in rows:
        s, ses, rev = expected[row["id"]]
        assert (row["student_count"], row["session_count"], row["active_revenue"], row["total_revenue"]) == (s, ses, rev, rev)


def test_classes_list_query_count_does_not_grow_with_classes(client, auth, db_session_factory):
    from app.main import app  # noqa: F401  (engine bound through factory)
    engine = db_session_factory.kw["bind"]
    counter = {"n": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _count(*a, **k):
        counter["n"] += 1

    for i in range(6):
        c = client.post("/api/classes", json={"name": f"L{i}"}, headers=auth).json()
        add_student(client, auth, c["id"], "A", 1000)
    counter["n"] = 0
    assert client.get("/api/classes", headers=auth).status_code == 200
    # auth lookup + classes + 2 aggregate queries; không phụ thuộc số lớp
    assert counter["n"] <= 5, counter["n"]


def test_sessions_pagination_and_default_returns_all(client, auth, classroom):
    ids = [add_student(client, auth, classroom["id"], "A", 1000)["id"]]
    _make_sessions(client, auth, classroom["id"], ids, 5)
    url = f"/api/classes/{classroom['id']}/sessions"
    assert len(client.get(url, headers=auth).json()) == 5
    page1 = client.get(url, params={"limit": 2}, headers=auth).json()
    page2 = client.get(url, params={"limit": 2, "offset": 2}, headers=auth).json()
    assert [s["session_date"] for s in page1] == ["2026-10-05", "2026-10-04"]
    assert [s["session_date"] for s in page2] == ["2026-10-03", "2026-10-02"]
    assert page1[0]["records"][0]["student_name_snapshot"] == "A"
    assert client.get(url, params={"limit": 0}, headers=auth).status_code == 422


def test_classroom_detail_average_attendance(client, auth, classroom):
    ids = [add_student(client, auth, classroom["id"], n, 1000)["id"] for n in ("A", "B")]
    for d, present in ((1, ids), (2, ids[:1])):
        client.post(f"/api/classes/{classroom['id']}/sessions",
                    json={"session_date": f"2026-10-0{d}", "present_student_ids": present}, headers=auth)
    detail = client.get(f"/api/classes/{classroom['id']}", headers=auth).json()
    assert detail["session_count"] == 2
    assert detail["average_attendance"] == 1.5
    assert detail["active_revenue"] == 3000.0


def test_duplicate_session_date_blocked_by_database(db_session_factory, client, auth, classroom):
    from sqlalchemy.exc import IntegrityError
    from app.models.session import AttendanceSession
    add_student(client, auth, classroom["id"], "A", 1000)
    db = db_session_factory()
    db.add(AttendanceSession(classroom_id=classroom["id"], session_date=date(2026, 10, 1)))
    db.commit()
    db.add(AttendanceSession(classroom_id=classroom["id"], session_date=date(2026, 10, 1)))
    try:
        db.commit()
        raised = False
    except IntegrityError:
        db.rollback()
        raised = True
    assert raised


def test_unique_index_migration_skips_when_duplicates_exist(monkeypatch):
    import app.main as main
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE attendance_sessions (id TEXT, classroom_id TEXT, session_date DATE)"))
        c.execute(text("INSERT INTO attendance_sessions VALUES ('1','c','2026-10-01'),('2','c','2026-10-01')"))
    monkeypatch.setattr(main, "engine", eng)
    main.ensure_unique_session_per_day()  # không được ném lỗi, không được xóa dữ liệu
    with eng.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM attendance_sessions")).scalar() == 2
        idx = c.execute(text("SELECT name FROM sqlite_master WHERE type='index' AND name='uq_session_class_date'")).all()
        assert idx == []


def test_unique_index_migration_creates_index_when_clean(monkeypatch):
    import app.main as main
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with eng.begin() as c:
        c.execute(text("CREATE TABLE attendance_sessions (id TEXT, classroom_id TEXT, session_date DATE)"))
        c.execute(text("INSERT INTO attendance_sessions VALUES ('1','c','2026-10-01'),('2','c','2026-10-02')"))
    monkeypatch.setattr(main, "engine", eng)
    main.ensure_unique_session_per_day()
    main.ensure_unique_session_per_day()  # idempotent
    with eng.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM sqlite_master WHERE name='uq_session_class_date'")).scalar() == 1


def test_concurrency_limiter_caps_parallel_requests_and_rejects_on_timeout():
    from app.main import ConcurrencyLimitMiddleware

    state = {"active": 0, "peak": 0}

    async def inner(scope, receive, send):
        state["active"] += 1
        state["peak"] = max(state["peak"], state["active"])
        await asyncio.sleep(0.05)
        state["active"] -= 1
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def call(app):
        sent = []

        async def send(m):
            sent.append(m)
        await app({"type": "http"}, None, send)
        return sent[0]["status"]

    async def run():
        app = ConcurrencyLimitMiddleware(inner, limit=3)
        statuses = await asyncio.gather(*[call(app) for _ in range(12)])
        assert set(statuses) == {200} and state["peak"] == 3
        slow = ConcurrencyLimitMiddleware(inner, limit=1, wait_seconds=0.01)
        statuses = await asyncio.gather(*[call(slow) for _ in range(4)])
        assert 503 in statuses and 200 in statuses

    asyncio.run(run())
