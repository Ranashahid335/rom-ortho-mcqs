import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_r8_qa.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-for-r8-qa-suite")

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_dashboard_v2_routes_registered_and_protected():
    paths = {r.path for r in app.routes}
    assert "/api/dashboard/summary" in paths
    assert "/api/dashboard/daily-target" in paths
    assert client.get("/api/dashboard/summary").status_code in (401, 403)
    assert client.post("/api/dashboard/daily-target", json={"daily_target": 25}).status_code in (401, 403)

def test_first_attempt_vs_overall_accuracy_logic():
    # Chronological answers for user A: mcq1 wrong then right; mcq2 right
    attempts = [
        ("mcq1", False),
        ("mcq1", True),
        ("mcq2", True),
    ]
    first = {}
    for mid, ok in attempts:
        if mid not in first:
            first[mid] = ok
    assert len(first) == 2
    assert sum(1 for v in first.values() if v) / len(first) == 0.5  # 50% first-attempt accuracy
    assert sum(1 for _, ok in attempts if ok) / len(attempts) == round(2 / 3, 4)  # 66.7% overall
