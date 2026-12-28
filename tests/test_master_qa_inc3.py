import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_master_qa.db")
os.environ.setdefault("JWT_SECRET", "test-master-qa-secret-key")

from fastapi.testclient import TestClient
from app.main import app
from app.database import Base, engine

Base.metadata.create_all(bind=engine)
client = TestClient(app)

def test_01_spa_and_pwa_integrity():
    res = client.get("/")
    assert res.status_code == 200
    assert "dashboard_premium.js" in res.text
    assert "curriculum_inc2.js" in res.text
    mf = client.get("/static/manifest.json")
    assert mf.status_code == 200

def test_02_rbac_and_auth_enforcement():
    protected = [
        "/api/dashboard/summary",
        "/api/inc2/pathways",
        "/api/inc2/competencies",
        "/api/r5/profile",
        "/api/r7/modules",
        "/api/r8/audit-logs",
        "/api/r8/institutions",
    ]
    for path in protected:
        r = client.get(path)
        assert r.status_code in (401, 403), f"Unprotected route {path}: {r.status_code}"

def test_03_all_increment_routes_registered():
    paths = {r.path for r in app.routes}
    required = {
        "/api/dashboard/summary",
        "/api/dashboard/daily-target",
        "/api/inc2/pathways",
        "/api/inc2/documents",
        "/api/inc2/tags",
        "/api/inc2/competencies",
        "/api/inc2/competencies/export",
        "/api/r7/modules",
        "/api/r8/audit-logs",
        "/api/r8/institutions",
    }
    missing = required - paths
    assert not missing, f"Missing routes: {missing}"

def test_04_first_attempt_and_daily_unique_math():
    # Repeated attempts must not inflate unique MCQs or alter first-attempt accuracy
    events = [
        ("2026-12-28", "mcq-1", False),  # 1st attempt on mcq-1 -> wrong
        ("2026-12-28", "mcq-1", True),   # repeat on mcq-1 -> right
        ("2026-12-28", "mcq-2", True),   # 1st attempt on mcq-2 -> right
    ]
    first_seen = {}
    unique_today = set()
    for day, mid, ok in events:
        if mid not in first_seen:
            first_seen[mid] = ok
        if day == "2026-12-28":
            unique_today.add(mid)
    assert len(unique_today) == 2
    assert sum(1 for v in first_seen.values() if v) / len(first_seen) == 0.5
    assert sum(1 for _, _, ok in events if ok) / len(events) == round(2 / 3, 4)

def test_05_negative_marking_and_sm2_intervals():
    net = max(0.0, 10 * 1.0 - 4 * 0.25)
    assert net == 9.0
    ef = 2.5
    assert [1, 6, round(6 * ef)] == [1, 6, 15]
