"""app/ui.py: Streamlit AppTest ile, ajan sahte (LLM yok)."""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

UI = str(Path(__file__).resolve().parent.parent / "app" / "ui.py")
FAKE = {"agent": "groundedsql", "status": "answered", "answer": "AL en yüksek.",
        "plan": {"metrics": ["late_delivery_rate"], "dimensions": ["customer_state"]},
        "sql": "select 1", "columns": ["customer_state", "late_delivery_rate"], "rows": [["AL", 0.207]],
        "warnings": [], "latency_s": 1.0, "usage": {"total_tokens": 4500}}


@pytest.fixture
def app(monkeypatch):
    from agent import baseline, graph
    calls = []
    monkeypatch.setattr(graph, "ask", lambda q, role="analyst", **k: calls.append(("g", q, role)) or FAKE)
    monkeypatch.setattr(baseline, "ask", lambda q, role="analyst", **k: calls.append(("b", q, role)) or {**FAKE, "agent": "baseline"})
    at = AppTest.from_file(UI, default_timeout=60)
    at.calls = calls
    return at


def test_ask_shows_table_and_sql(app):
    app.run()
    app.text_input(key="question").input("2017 geç teslim").run()
    next(b for b in app.button if b.label == "Sor").click().run()
    assert not app.exception
    assert app.success[0].value == "Cevaplandı"
    assert app.dataframe[0].value.iloc[0, 0] == "AL"
    assert any(c.value == "select 1" for c in app.code)
    assert app.calls == [("g", "2017 geç teslim", "analyst")]


def test_query_params_autorun_with_role_and_compare(app):
    app.query_params["q"] = "En iyi satıcı kim?"
    app.query_params["role"] = "seller_team"
    app.query_params["compare"] = "1"
    app.run()
    assert not app.exception
    assert sorted(app.calls) == [("b", "En iyi satıcı kim?", "seller_team"), ("g", "En iyi satıcı kim?", "seller_team")]
