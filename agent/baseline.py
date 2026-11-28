"""Karşılaştırma için düz text-to-SQL ajanı. Bilerek basit.

LLM şemayı (tablo, kolon, tip) görür ve SQL'i kendisi yazar. Metrik katmanı,
domain kuralı, dönem kontrolü yok. Güvenlik için aynı doğrulayıcıdan sadece
"salt okuma + izinli tablolar" kontrolü geçer ve aynı salt okunur bağlantıda
çalışır. Sonuç, GroundedSQL'deki aynı açıklama adımıyla anlatılır ki gecikme
karşılaştırması adil olsun.

    from agent.baseline import ask
    ask("2017'de geç teslim oranı en yüksek eyalet hangisi?")
"""
import json
import re
import time
from functools import lru_cache

from agent.compiler import load_spec
from agent.executor import ExecutionError, connection, run_query, to_records
from agent.graph import EXPLAIN_PROMPT
from agent.llm import add_usage, chat
from agent.policy import DEFAULT_ROLE, UnknownRole, deny_columns
from agent.validator import validate_sql

SQL_PROMPT = """You write DuckDB SQL for business questions.
Return exactly one read-only SELECT query in a ```sql``` block and nothing else.
Use only the tables below (schema-qualified, e.g. marts.fct_orders).

Datasets:
- Olist: a Brazilian e-commerce marketplace (orders, items, customers, sellers, products, reviews). Amounts in BRL.
- REES46: clickstream of a multi-category online store (view / cart / purchase events, sessions).

Tables:
{schema}"""


@lru_cache(maxsize=1)
def schema_text() -> str:
    relations = sorted({m["relation"] for m in load_spec()["models"].values()})
    rows = connection().cursor().execute(
        """
        select table_schema || '.' || table_name, column_name, data_type
        from information_schema.columns
        where table_schema || '.' || table_name in (select unnest(?))
        order by 1, ordinal_position
        """,
        [relations],
    ).fetchall()
    tables: dict[str, list[str]] = {}
    for t, c, ty in rows:
        tables.setdefault(t, []).append(f"{c} {ty}")
    return "\n".join(f"- {t}({', '.join(cols)})" for t, cols in tables.items())


class _Done(Exception):
    """explain=False iken açıklama adımını atlamak için."""


def extract_sql(text: str) -> str:
    # ```sql, ```duckdb, ```sqlite ... ya da etiketsiz; kapanmamış blok da kabul.
    m = re.search(r"```[\w-]*[ \t]*\n?(.*?)(?:```|\Z)", text, re.S)
    return (m.group(1) if m else text).strip().rstrip(";")


def ask(question: str, explain: bool = True, role: str = DEFAULT_ROLE) -> dict:
    started = time.perf_counter()
    usage: dict = {}
    timings: dict = {}
    out = {"agent": "baseline", "role": role, "question": question, "plan": None, "warnings": [], "columns": [], "rows": [],
           "error": None, "attempts": 1}

    try:
        t = time.perf_counter()
        msg = chat().invoke([("system", SQL_PROMPT.format(schema=schema_text())), ("human", question)])
        add_usage(usage, msg)
        sql = extract_sql(msg.content)
        timings["generate"] = round(time.perf_counter() - t, 3)
        out["sql"] = sql

        v = validate_sql(sql, load_spec(), single_domain=False, deny_columns=deny_columns(role))
        role_errors = [e for e in v.errors if e.startswith(("Bu rol", "Kısıtlı rolde"))]
        if not v.ok and role_errors and len(role_errors) == len(v.errors):
            # Aynı erişim kontrolü: rolün göremeyeceği kolona dokunan SQL çalıştırılmaz.
            out.update(status="rejected:role_denied", answer=" ".join(v.errors),
                       error={"code": "role_denied", "message": " ".join(v.errors)})
        elif not v.ok:
            out.update(status="error:invalid_sql", answer="", error={"code": "invalid_sql", "message": " ".join(v.errors)})
        else:
            t = time.perf_counter()
            r = run_query(sql)
            out.update(columns=r.columns, rows=[list(x) for x in r.rows])
            timings["execute"] = round(time.perf_counter() - t, 3)
            if not explain:
                out.update(status="answered", answer="")
                raise _Done
            t = time.perf_counter()
            payload = {"soru": question, "sql": sql,
                       "dönem": "SQL'deki tarih koşullarından oku; tarih koşulu yoksa tüm veri dönemi",
                       "sonuç": json.loads(to_records(r)), "satır_sayısı": len(r.rows), "kesildi": r.truncated}
            exp = chat("writer").invoke([("system", EXPLAIN_PROMPT),
                                         ("human", json.dumps(payload, ensure_ascii=False, default=str))])
            add_usage(usage, exp)
            timings["explain"] = round(time.perf_counter() - t, 3)
            out.update(status="answered", answer=exp.content.strip())
    except _Done:
        pass
    except ExecutionError as e:
        out.update(status="error:execution_error", answer="", error={"code": "execution_error", "message": str(e)})
    except UnknownRole as e:
        out.update(status="error:unknown_role", answer=str(e), error={"code": "unknown_role", "message": str(e)})
    except Exception as e:  # LLM ya da beklenmedik hata: toplu çalıştırma durmasın
        out.update(status="error:internal", answer="",
                   error={"code": "internal", "message": f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"})
    out.setdefault("sql", None)

    out.update(usage=usage, timings=timings, latency_s=round(time.perf_counter() - started, 2))
    return out
