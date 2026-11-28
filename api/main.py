"""GroundedSQL HTTP API.

    uvicorn api.main:app --reload          # proje kökünden
    curl -X POST localhost:8000/ask -H "Content-Type: application/json" \\
         -d '{"question": "2017de geç teslim oranı en yüksek 5 eyalet?", "role": "analyst"}'

Uç noktalar:
- POST /ask      soru -> cevap, sonuç tablosu, SQL, kullanılan metrikler, süre
- GET  /metrics  metrik kataloğu (ad, etiket, domain, açıklama, boyutlar)
- GET  /roles    roller ve gizli kolonları
- GET  /health   veritabanı erişimi
"""
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from agent.compiler import load_spec
from agent.policy import DEFAULT_ROLE, load_roles

app = FastAPI(
    title="GroundedSQL",
    description="İş sorularını tanımlı metriklere dayanarak cevaplayan LLM ajanı.",
    version="0.8.0",
)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500, examples=["2017'de geç teslim oranı en yüksek 5 eyalet hangileri?"])
    role: str = Field(default=DEFAULT_ROLE, examples=["analyst", "seller_team"])
    agent: Literal["groundedsql", "baseline"] = "groundedsql"
    explain: bool = True


class AskResponse(BaseModel):
    agent: str
    role: str
    status: str = Field(description="answered | clarify | rejected:<neden> | error:<kod>")
    answer: str
    metrics: list[str] = []
    dimensions: list[str] = []
    sql: str | None = None
    columns: list[str] = []
    rows: list[list[Any]] = []
    warnings: list[str] = []
    latency_s: float
    tokens: int = 0


@app.get("/health")
def health() -> dict:
    from agent.executor import run_query
    try:
        run_query("select 1 from marts.dim_date limit 1")
    except Exception as e:
        raise HTTPException(503, f"Veritabanına erişilemiyor: {e}") from None
    return {"status": "ok"}


@app.get("/roles")
def roles() -> dict:
    return {name: {"description": " ".join(r.get("description", "").split()), "deny_columns": r.get("deny_columns") or []}
            for name, r in load_roles().items()}


@app.get("/metrics")
def metrics() -> list[dict]:
    return [{"name": m["name"], "label": m["label"], "domain": m["domain"],
             "description": " ".join(m["description"].split()), "dimensions": m["dimensions"]}
            for m in load_spec()["metrics"]]


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    # def (async değil): FastAPI bunu thread havuzunda çalıştırır; ajan senkron, LLM ve DuckDB çağrıları bloklayıcı.
    if req.role not in load_roles():
        raise HTTPException(400, f"Tanımsız rol: {req.role}. Roller: {', '.join(load_roles())}")
    if req.agent == "baseline":
        from agent.baseline import ask as run
    else:
        from agent.graph import ask as run
    out = run(req.question, explain=req.explain, role=req.role)
    plan = out.get("plan") or {}
    return AskResponse(
        agent=out["agent"],
        role=req.role,
        status=out["status"],
        answer=out.get("answer") or "",
        metrics=plan.get("metrics") or [],
        dimensions=plan.get("dimensions") or [],
        sql=out.get("sql"),
        columns=out.get("columns") or [],
        rows=[[_jsonable(v) for v in r] for r in out.get("rows") or []],
        warnings=out.get("warnings") or [],
        latency_s=out.get("latency_s", 0.0),
        tokens=int((out.get("usage") or {}).get("total_tokens", 0)),
    )


def _jsonable(v):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if hasattr(v, "isoformat"):
        return v.isoformat()
    try:
        return float(v)  # Decimal
    except (TypeError, ValueError):
        return str(v)
