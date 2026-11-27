"""metrics/metrics.yml -> SQL.

Şimdilik en basit hali: bir metrik + boyutlar (+ isteğe bağlı ek WHERE) -> SELECT.
6. haftada tarih aralığı, filtre doğrulama, domain kontrolü ve rol kısıtları eklenecek.

    from agent.compiler import load_spec, compile_metric
    spec = load_spec()
    sql = compile_metric(spec, "gmv", ["product_category"])
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "metrics" / "metrics.yml"


def load_spec(path: Path = SPEC_PATH) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def get_metric(spec: dict, name: str) -> dict:
    for m in spec["metrics"]:
        if m["name"] == name:
            return m
    raise KeyError(f"tanımsız metrik: {name}")


def dimension_column(spec: dict, name: str) -> str:
    if name in spec["time_dimensions"]:
        return spec["time_dimensions"][name]["column"]
    return spec["dimensions"][name]["column"]


def metric_filter(spec: dict, metric: dict) -> str | None:
    f = metric.get("filter")
    if f is None:
        return None
    return spec.get("filters", {}).get(f, f)


def compile_metric(spec: dict, metric_name: str, dims: list[str] | None = None, where: str | None = None) -> str:
    """Metriği verilen boyutlarla gruplayan SQL'i döndürür.

    `where` kullanıcı filtresidir (ör. "dim_date.year_month between '2017-01' and '2017-12'");
    zaman boyutlarındaki kolonları kullanıyorsa dim_date join'i otomatik eklenir.
    """
    dims = dims or []
    metric = get_metric(spec, metric_name)
    model = spec["models"][metric["model"]]

    aliases: list[str] = []
    for d in dims:
        alias = dimension_column(spec, d).split(".")[0]
        if alias != "f" and alias not in aliases:
            aliases.append(alias)
    if where and "dim_date." in where and "dim_date" not in aliases:
        aliases.append("dim_date")

    joins = []
    for alias in aliases:
        if alias == "dim_date":
            on = f"dim_date.date = f.{model['time_column']}"
        else:
            on = model["joins"][alias]
        joins.append(f"join {spec['models'][alias]['relation']} {alias} on {on}")

    select = [f"{dimension_column(spec, d)} as {d}" for d in dims]
    select.append(f"{metric['expression'].strip()} as {metric['name']}")

    sql = f"select {', '.join(select)}\nfrom {model['relation']} f"
    if joins:
        sql += "\n" + "\n".join(joins)
    conditions = [c for c in (metric_filter(spec, metric), where) if c]
    if conditions:
        sql += "\nwhere " + " and ".join(f"({c})" for c in conditions)
    if dims:
        sql += "\ngroup by all"
    return sql
