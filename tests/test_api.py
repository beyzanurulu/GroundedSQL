"""api/main.py. Ajan sahte (LLM çağrısı yok)."""
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import main

from agent.executor import warehouse_path  # noqa: E402

DB = warehouse_path()  # DUCKDB_PATH dahil (CI küçük veritabanı kullanır)
client = TestClient(main.app)


@pytest.fixture
def fake_agent(monkeypatch):
    calls = []

    def fake_ask(question, explain=True, role="analyst"):
        calls.append({"question": question, "explain": explain, "role": role})
        return {"agent": "groundedsql", "status": "answered", "answer": "AL %20,7",
                "plan": {"metrics": ["late_delivery_rate"], "dimensions": ["customer_state"]},
                "sql": "select 1", "columns": ["customer_state", "late_delivery_rate"],
                "rows": [["AL", Decimal("0.2071")]], "warnings": ["uyarı"], "latency_s": 1.2,
                "usage": {"total_tokens": 4500}}

    from agent import graph
    monkeypatch.setattr(graph, "ask", fake_ask)
    return calls


def test_ask_returns_result_sql_metric_and_time(fake_agent):
    r = client.post("/ask", json={"question": "2017 geç teslim oranı", "role": "seller_team"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "answered" and body["metrics"] == ["late_delivery_rate"]
    assert body["rows"] == [["AL", 0.2071]] and body["sql"] == "select 1"
    assert body["latency_s"] == 1.2 and body["tokens"] == 4500 and body["role"] == "seller_team"
    assert fake_agent == [{"question": "2017 geç teslim oranı", "explain": True, "role": "seller_team"}]


def test_unknown_role_is_400(fake_agent):
    r = client.post("/ask", json={"question": "herhangi bir soru", "role": "admin"})
    assert r.status_code == 400 and not fake_agent


def test_validation_errors():
    assert client.post("/ask", json={"question": ""}).status_code == 422
    assert client.post("/ask", json={"question": "soru", "agent": "gpt"}).status_code == 422


def test_roles_and_metrics_endpoints():
    roles = client.get("/roles").json()
    assert "customer_unique_id" in roles["seller_team"]["deny_columns"]
    metrics = client.get("/metrics").json()
    assert any(m["name"] == "gmv" and m["domain"] == "orders" for m in metrics)


@pytest.mark.skipif(not DB.exists(), reason="warehouse.duckdb yok")
def test_health():
    assert client.get("/health").json() == {"status": "ok"}
