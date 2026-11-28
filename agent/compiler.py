"""metrics/metrics.yml + QueryPlan -> SQL.

LLM bu dosyaya hiç dokunmaz. Planı doğrular (metrik var mı, boyut izinli mi, iki
domain karışıyor mu, tarih veri döneminde mi) ve SQL'i burada, kodla üretir.

    from agent.compiler import load_spec, compile_plan
    compiled = compile_plan(load_spec(), plan)
    compiled.sql, compiled.warnings
"""
import difflib
import os
from dataclasses import dataclass, field
import calendar
from datetime import date, timedelta
from pathlib import Path

import yaml

from agent.plan import Filter, QueryPlan

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "metrics" / "metrics.yml"
MAX_METRICS = 3
MAX_DIMENSIONS = 2
MAX_ROWS = 500
PLACEHOLDER_DIMENSIONS = {"brand", "category", "category_code", "product_category"}


def load_spec(path: Path = SPEC_PATH) -> dict:
    spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    # Demo gibi verinin bir kesitiyle çalışan ortamlar domain dönemlerini daraltabilir:
    # METRICS_OVERRIDES=demo/metrics_overrides.yml -> domains.<ad>.<alan> üzerine yazılır.
    overrides = os.environ.get("METRICS_OVERRIDES")
    if overrides:
        extra = yaml.safe_load(Path(overrides).read_text(encoding="utf-8")) or {}
        for name, fields in (extra.get("domains") or {}).items():
            spec["domains"][name].update(fields)
    return spec


class PlanError(Exception):
    """Plan metrik katmanıyla cevaplanamıyor. code ajanın ne diyeceğini belirler."""

    def __init__(self, code: str, message: str, suggestions: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.suggestions = suggestions or []


@dataclass
class Compiled:
    sql: str
    domain: str
    metrics: list[str]
    dimensions: list[str]
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------------------
def get_metric(spec: dict, name: str) -> dict:
    for m in spec["metrics"]:
        if m["name"] == name:
            return m
    raise PlanError("undefined_metric", f"Tanımlı olmayan metrik: {name}", suggest_metrics(spec, name))


def suggest_metrics(spec: dict, text: str, n: int = 3) -> list[str]:
    """Ada, etikete ve eş anlamlılara göre en yakın metrikler."""
    text = text.lower().replace("_", " ")
    scored = []
    for m in spec["metrics"]:
        keys = [m["name"].replace("_", " "), m["label"].lower(), *[s.lower() for s in m.get("synonyms", [])]]
        score = max(difflib.SequenceMatcher(None, text, k).ratio() for k in keys)
        if any(k in text or text in k for k in keys):
            score += 0.5
        scored.append((score, m["name"]))
    return [name for score, name in sorted(scored, reverse=True)[:n] if score > 0.3]


def is_time_dimension(spec: dict, name: str) -> bool:
    return name in spec["time_dimensions"]


def dimension_column(spec: dict, name: str) -> str:
    if is_time_dimension(spec, name):
        return spec["time_dimensions"][name]["column"]
    if name not in spec["dimensions"]:
        raise PlanError("unknown_dimension", f"Tanımlı olmayan boyut: {name}")
    return spec["dimensions"][name]["column"]


def check_dimension(spec: dict, metric: dict, name: str) -> None:
    if is_time_dimension(spec, name):
        return
    if name not in spec["dimensions"]:
        close = difflib.get_close_matches(name, list(spec["dimensions"]) + list(spec["time_dimensions"]), n=3)
        raise PlanError("unknown_dimension", f"Tanımlı olmayan boyut: {name}", close)
    dim = spec["dimensions"][name]
    if dim["domain"] != metric["domain"]:
        raise PlanError(
            "cross_domain",
            f"'{name}' boyutu {dim['domain']} verisine, '{metric['name']}' metriği {metric['domain']} "
            "verisine ait. Bu iki veri seti birbirine bağlı değil.",
        )
    if name not in metric["dimensions"]:
        raise PlanError(
            "dimension_not_allowed",
            f"'{metric['name']}' metriği '{name}' boyutuyla kırılamıyor.",
            metric["dimensions"] + list(spec["time_dimensions"]),
        )


def sql_literal(value: str) -> str:
    # Değerler her zaman metin literal'i; DuckDB kolon tipine kendisi çevirir
    # (year = '2017', is_weekend = 'true'). Tek tırnak kaçırılır.
    return "'" + str(value).replace("'", "''") + "'"


def filter_condition(spec: dict, flt: Filter) -> str:
    col = dimension_column(spec, flt.dimension)
    if not flt.values:
        raise PlanError("invalid_filter", f"'{flt.dimension}' filtresinde değer yok.")
    if flt.op in ("in", "not in"):
        return f"{col} {flt.op} ({', '.join(sql_literal(v) for v in flt.values)})"
    if len(flt.values) != 1:
        raise PlanError("invalid_filter", f"'{flt.op}' tek değer alır: {flt.dimension}")
    return f"{col} {flt.op} {sql_literal(flt.values[0])}"


def parse_date(text: str | None, label: str) -> date | None:
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise PlanError("invalid_date", f"{label} tarihi YYYY-MM-DD olmalı: {text}") from None


# ---------------------------------------------------------------------------------------
# Tek metrik -> SQL
# ---------------------------------------------------------------------------------------
def compile_metric(
    spec: dict,
    metric_name: str,
    dims: list[str] | None = None,
    where: str | None = None,
    filter_dims: list[str] | None = None,
) -> str:
    """Bir metriği verilen boyutlarla gruplayan SELECT.

    where: ek koşul (filtreler, tarih aralığı). filter_dims: where'de kullanılan
    boyutlar; join'leri eklensin diye. "dim_date." geçen where için takvim join'i
    otomatik eklenir.
    """
    dims = dims or []
    metric = get_metric(spec, metric_name)
    model = spec["models"][metric["model"]]

    aliases: list[str] = []
    for d in dims + (filter_dims or []):
        alias = dimension_column(spec, d).split(".")[0]
        if alias != "f" and alias not in aliases:
            aliases.append(alias)
    if where and "dim_date." in where and "dim_date" not in aliases:
        aliases.append("dim_date")

    joins = []
    for alias in aliases:
        on = f"dim_date.date = f.{model['time_column']}" if alias == "dim_date" else model["joins"][alias]
        joins.append(f"join {spec['models'][alias]['relation']} {alias} on {on}")

    select = [f"{dimension_column(spec, d)} as {d}" for d in dims]
    select.append(f"{metric['expression'].strip()} as {metric['name']}")
    if dims and metric.get("support"):
        # Oran/ortalama kırılımlarında grup büyüklüğü: küçük grupları ayırt etmek için.
        select.append(f"{metric['support'].strip()} as {metric['name']}_n")

    sql = f"select {', '.join(select)}\nfrom {model['relation']} f"
    if joins:
        sql += "\n" + "\n".join(joins)
    base_filter = metric.get("filter")
    base_filter = spec.get("filters", {}).get(base_filter, base_filter) if base_filter else None
    conditions = [c for c in (base_filter, where) if c]
    if conditions:
        sql += "\nwhere " + " and ".join(f"({c})" for c in conditions)
    if dims:
        sql += "\ngroup by all"
    return sql


# ---------------------------------------------------------------------------------------
# Zaman boyutu filtrelerinden tarih sınırı
# ---------------------------------------------------------------------------------------
PERIOD_DIMENSIONS = ("year", "year_month", "year_quarter", "date", "week")


def value_span(dimension: str, value: str) -> tuple[date, date]:
    """'2017' -> (2017-01-01, 2017-12-31); '2017-Q4', '2018-03', '2018-03-05' benzer."""
    v = value.strip()
    try:
        if dimension == "year":
            y = int(v)
            return date(y, 1, 1), date(y, 12, 31)
        if dimension == "year_month":
            y, m = (int(x) for x in v.split("-"))
            return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
        if dimension == "year_quarter":
            y, q = v.upper().split("-Q")
            y, q = int(y), int(q)
            end_m = 3 * q
            return date(y, end_m - 2, 1), date(y, end_m, calendar.monthrange(y, end_m)[1])
        d = date.fromisoformat(v)
        return (d, d + timedelta(days=6)) if dimension == "week" else (d, d)
    except (ValueError, TypeError):
        raise PlanError("invalid_filter", f"'{dimension}' değeri anlaşılamadı: {value}") from None


def filter_bounds(flt: Filter) -> tuple[date | None, date | None] | None:
    """Zaman boyutu filtresinin kapsadığı en geniş aralık; dönem kontrolü için."""
    if flt.dimension not in PERIOD_DIMENSIONS or flt.op in ("!=", "not in") or not flt.values:
        return None
    spans = [value_span(flt.dimension, v) for v in flt.values]
    if flt.op in ("=", "in"):
        return min(a for a, _ in spans), max(b for _, b in spans)
    if flt.op == ">=":
        return min(a for a, _ in spans), None
    if flt.op == ">":
        return max(b for _, b in spans) + timedelta(days=1), None
    if flt.op == "<=":
        return None, max(b for _, b in spans)
    if flt.op == "<":
        return None, min(a for a, _ in spans) - timedelta(days=1)
    return None


def partial_groups(dims: list[str], lo: date, hi: date, rel_start: date, rel_end: date) -> list[str]:
    """Kırılımdaki yıl/çeyreklerden sürekli veri döneminin tam içinde olmayanlar."""
    out = []
    if "year" in dims:
        for y in range(lo.year, hi.year + 1):
            if date(y, 1, 1) < rel_start or date(y, 12, 31) > rel_end:
                out.append(str(y))
    if "year_quarter" in dims:
        for y in range(lo.year, hi.year + 1):
            for q in range(1, 5):
                a, b = value_span("year_quarter", f"{y}-Q{q}")
                if b < lo or a > hi:
                    continue
                if a < rel_start or b > rel_end:
                    out.append(f"{y}-Q{q}")
    return out


# ---------------------------------------------------------------------------------------
# Plan -> SQL
# ---------------------------------------------------------------------------------------
def compile_plan(spec: dict, plan: QueryPlan, deny_columns: set[str] | None = None) -> Compiled:
    if plan.action != "answer":
        raise PlanError("not_answerable", "Plan cevaplanabilir değil (clarify/reject).")
    if not plan.metrics:
        raise PlanError("empty_plan", "Planda metrik yok.")
    if len(plan.metrics) > MAX_METRICS:
        raise PlanError("too_many_metrics", f"En fazla {MAX_METRICS} metrik.")
    if len(plan.dimensions) > MAX_DIMENSIONS:
        raise PlanError("too_many_dimensions", f"En fazla {MAX_DIMENSIONS} boyut.")

    metrics = [get_metric(spec, m) for m in dict.fromkeys(plan.metrics)]
    domains = {m["domain"] for m in metrics}
    if len(domains) > 1:
        raise PlanError(
            "cross_domain",
            "Metrikler farklı veri setlerinden ("
            + ", ".join(f"{m['name']}: {m['domain']}" for m in metrics)
            + "). Olist ve REES46 birbirine bağlı değil.",
        )
    domain = domains.pop()
    dom = spec["domains"][domain]
    warnings: list[str] = []

    dims = list(dict.fromkeys(plan.dimensions))
    filter_dims = [f.dimension for f in plan.filters]
    for d in dims + filter_dims:
        # Rol kısıtı: kısıtlı bir kolona dayanan boyutla kırmak ya da filtrelemek yasak.
        column = dimension_column(spec, d).split(".")[-1].lower()
        if deny_columns and column in deny_columns:
            raise PlanError("role_denied", f"Bu rol '{d}' boyutunu göremez ({column}).")
    for m in metrics:
        for d in dims + filter_dims:
            check_dimension(spec, m, d)
        realized = spec.get("filters", {}).get("realized_order")
        if m.get("filter") == "realized_order" and realized:
            for f in plan.filters:
                if f.dimension == "order_status" and f.op in ("=", "in") and set(f.values) <= {"canceled", "unavailable"}:
                    raise PlanError(
                        "filter_conflict",
                        f"'{m['name']}' iptal ve stok yok siparişleri zaten dışarıda bırakıyor; "
                        "iptaller için canceled_order_count ya da cancellation_rate.",
                        ["canceled_order_count", "cancellation_rate"],
                    )

    # --- tarih aralığı: date_from/date_to + zaman boyutu filtreleri (year = '2017' gibi)
    d_from = parse_date(plan.date_from, "Başlangıç")
    d_to = parse_date(plan.date_to, "Bitiş")
    if d_from and d_to and d_from > d_to:
        raise PlanError("invalid_date", f"Tarih aralığı ters: {d_from} > {d_to}")
    lo, hi = d_from, d_to
    for f in plan.filters:
        bounds = filter_bounds(f)
        if bounds:
            a, b = bounds
            lo = max(lo, a) if (lo and a) else (lo or a)
            hi = min(hi, b) if (hi and b) else (hi or b)
    data_start, data_end = date.fromisoformat(dom["data_start"]), date.fromisoformat(dom["data_end"])
    rel_start, rel_end = date.fromisoformat(dom["reliable_start"]), date.fromisoformat(dom["reliable_end"])
    if (hi and hi < data_start) or (lo and lo > data_end) or (lo and hi and lo > hi):
        raise PlanError(
            "out_of_period",
            f"İstenen dönem veri döneminin dışında. {domain} verisi {data_start} ile {data_end} arasında.",
        )
    eff_lo, eff_hi = max(lo or data_start, data_start), min(hi or data_end, data_end)
    time_dims = [d for d in dims if is_time_dimension(spec, d)]
    if lo or hi:
        if eff_lo < rel_start or eff_hi > rel_end:
            warnings.append(
                f"Kısmi dönem: sürekli veri {rel_start} .. {rel_end} arasında; istenen aralığın bir kısmında "
                "veri yok ya da çok az."
            )
    elif time_dims and (rel_start, rel_end) != (data_start, data_end):
        warnings.append(
            f"Dönemin uçları kısmi: sürekli veri {rel_start} .. {rel_end}; uçlardaki gruplar çok az veri içerir."
        )
    partial = partial_groups(dims, eff_lo, eff_hi, rel_start, rel_end)
    if partial:
        warnings.append(
            f"Kısmi gruplar: {', '.join(partial)} tam dönem değil. Bu gruplarla büyüme ya da kıyas yapılmamalı; "
            "aynı ayları karşılaştır."
        )
    if "month" in dims or "day_of_week" in dims:
        warnings.append(
            "month / day_of_week yıllar arası birleşik: veri dönemi eşit dağılmadığı için (ör. 1-8. aylar "
            "2017+2018, 9-12. aylar ağırlıkla 2017) karşılaştırma yanıltabilir; tek yıl seçmek daha doğru."
        )
    if lo or hi or time_dims:
        warnings.extend(dom.get("caveats", []))
    if PLACEHOLDER_DIMENSIONS & set(dims):
        warnings.append("'unknown' bir marka/kategori değil, eksik kayıt demektir; sıralamada ayrıca belirt.")

    conditions = [filter_condition(spec, f) for f in plan.filters]
    if d_from:
        conditions.append(f"f.{{time_column}} >= date '{d_from.isoformat()}'")
    if d_to:
        conditions.append(f"f.{{time_column}} <= date '{d_to.isoformat()}'")

    ctes, value_cols = [], []
    for i, m in enumerate(metrics):
        time_col = spec["models"][m["model"]]["time_column"]
        where = " and ".join(c.replace("{time_column}", time_col) for c in conditions) or None
        ctes.append(f"m{i} as (\n{compile_metric(spec, m['name'], dims, where, filter_dims)}\n)")
        cols = [m["name"]] + ([f"{m['name']}_n"] if dims and m.get("support") else [])
        value_cols.append([f"m{i}.{c}" for c in cols])
        warnings.extend(m.get("caveats", []))

    if len(metrics) == 1:
        sql = "with " + ",\n".join(ctes) + "\nselect * from m0"
    elif not dims:
        sql = "with " + ",\n".join(ctes) + "\nselect * from m0" + "".join(f" cross join m{i}" for i in range(1, len(metrics)))
    else:
        # Ortak anahtar kümesi + null-safe join. "full join using (d)" NULL grupları ikiye bölerdi.
        dim_list = ", ".join(dims)
        keys = "keys as (\n" + "\nunion\n".join(f"select {dim_list} from m{i}" for i in range(len(metrics))) + "\n)"
        select = [f"k.{d}" for d in dims] + [c for cols in value_cols for c in cols]
        joins = "".join(
            f"\nleft join m{i} on " + " and ".join(f"k.{d} is not distinct from m{i}.{d}" for d in dims)
            for i in range(len(metrics))
        )
        sql = "with " + ",\n".join(ctes + [keys]) + f"\nselect {', '.join(select)}\nfrom keys k" + joins

    if plan.order_by:
        allowed = {m["name"] for m in metrics} | set(dims)
        if plan.order_by.field not in allowed:
            raise PlanError("invalid_order", f"Sıralama alanı sonuçta yok: {plan.order_by.field}", sorted(allowed))
        sql += f"\norder by {plan.order_by.field} {plan.order_by.direction} nulls last"
    elif time_dims:
        sql += f"\norder by {', '.join(time_dims)}"
    elif dims:
        # Sıralama verilmemişse en büyük değerler önce; alfabetik ilk N satır yanıltır.
        sql += f"\norder by {metrics[0]['name']} desc nulls last"
    if dims:
        # Limit verilmemişse MAX_ROWS + 1: yürütücü fazlasını görüp sonucu "kesildi" diye işaretler.
        sql += f"\nlimit {min(plan.limit, MAX_ROWS) if plan.limit else MAX_ROWS + 1}"

    return Compiled(sql=sql, domain=domain, metrics=[m["name"] for m in metrics], dimensions=dims,
                    warnings=list(dict.fromkeys(warnings)))
