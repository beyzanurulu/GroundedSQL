"""SQL doğrulayıcı (sqlglot).

Derleyicinin ürettiği SQL'e de, baseline'ın LLM'e yazdırdığı SQL'e de uygulanır:
- tek ifade, sadece okuma (SELECT / WITH / UNION)
- sadece izinli tablolar (metrics.yml'deki modellerin relation'ları)
- tablo fonksiyonu ve dosya/ortam erişen fonksiyon yok (read_csv, glob, getenv ...)
- single_domain=True ise: aynı sorguda iki domain'in tablosu olamaz
- deny_columns: rolün göremeyeceği kolonlar (8. hafta, policies/roles.yml)
"""
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

FORBIDDEN_FUNCTIONS = {
    "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto", "read_text", "read_blob",
    "parquet_scan", "csv_scan", "glob", "getenv", "current_setting", "duckdb_settings", "duckdb_secrets",
    "query", "query_table", "sniff_csv", "parquet_metadata", "parquet_schema", "iceberg_scan", "delta_scan",
    # Tek bir skaler çağrıda dev liste/metin üretenler: EXPLAIN tahmini 1 satır gösterir ve
    # DuckDB kesme isteğini parça (chunk) arasında kontrol ettiği için zaman aşımına da takılmaz.
    # sqlglot range(...)'i generate_series olarak adlandırıyor.
    "generate_series", "range", "repeat", "list_resize", "array_resize",
}
WRITE_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter, exp.Command, exp.Merge,
    exp.Copy, exp.Pragma, exp.Set, exp.Use, exp.TruncateTable, exp.Attach, exp.Detach, exp.Transaction,
    exp.Commit, exp.Rollback, exp.LoadData, exp.Grant,
)


@dataclass
class Validation:
    ok: bool
    errors: list[str] = field(default_factory=list)
    tables: set[str] = field(default_factory=set)
    domains: set[str] = field(default_factory=set)


def _inside_count(node: exp.Expression) -> bool:
    """Kolon bir count / approx_count_distinct argümanı mı? (FILTER ya da OVER koşulu değil)"""
    child, parent = node, node.parent
    while parent is not None:
        if isinstance(parent, (exp.Count, exp.ApproxDistinct)) and child is not parent.args.get("filter"):
            return True
        if isinstance(parent, (exp.Filter, exp.Where, exp.Group, exp.Order, exp.Having, exp.Window)):
            return False
        child, parent = parent, parent.parent
    return False


def _star_over_table(stmt: exp.Expression) -> bool:
    """Bir '*' (ya da 't.*') gerçek bir tablodan mı seçiyor?

    CTE ya da alt sorgudan '*' serbest: o kaynakların kendi kolonları ayrıca denetleniyor
    (derleyicinin 'select * from m0' kalıbı). Kapsam çözülemezse güvenli tarafta kalınır.
    """
    try:
        scopes = traverse_scope(stmt)
    except Exception:
        return True
    for scope in scopes:
        stars = [s for s in scope.expression.find_all(exp.Star)
                 if s.find_ancestor(exp.Select) is scope.expression
                 and not isinstance(s.parent, exp.Func)]  # count(*) kolon döndürmez
        if not stars:
            continue
        for star in stars:
            qualifier = star.parent.table if isinstance(star.parent, exp.Column) else None
            sources = {qualifier: scope.sources.get(qualifier)} if qualifier else scope.sources
            if any(not isinstance(src, Scope) for src in sources.values()):
                return True
    return False


def allowed_relations(spec: dict) -> dict[str, str]:
    """'marts.fct_orders' -> 'orders' gibi, izinli tablo -> domain."""
    return {m["relation"].lower(): m["domain"] for m in spec["models"].values()}


def validate_sql(
    sql: str,
    spec: dict,
    single_domain: bool = True,
    deny_columns: set[str] | None = None,
) -> Validation:
    errors: list[str] = []
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        return Validation(False, [f"SQL ayrıştırılamadı: {str(e)[:200]}"])
    if len(statements) != 1:
        return Validation(False, [f"Tek bir ifade olmalı, {len(statements)} ifade var."])
    stmt = statements[0]

    if not isinstance(stmt, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        errors.append(f"Sadece SELECT izinli, bulunan: {type(stmt).__name__}.")
    for node in stmt.walk():
        if isinstance(node, WRITE_NODES):
            errors.append(f"Yasak ifade: {type(node).__name__}.")

    for fn in stmt.find_all(exp.Func):
        name = (fn.name if isinstance(fn, exp.Anonymous) else fn.sql_name()).lower()
        if name in FORBIDDEN_FUNCTIONS:
            errors.append(f"Yasak fonksiyon: {name}.")

    # Sadece gerçekten görünür bir CTE'ye çözülen tablo referanslarını atla. Tüm CTE adlarını
    # toplayıp atlamak "with pg_settings as (select * from pg_settings) ..." gibi sistem
    # view'larını içeri sokuyordu: DuckDB CTE'nin kendi içindeki adı gerçek tabloya çözer.
    cte_refs: set[int] = set()
    try:
        for scope in traverse_scope(stmt):
            for t in scope.tables:
                if not t.db and isinstance(scope.sources.get(t.alias_or_name), Scope):
                    cte_refs.add(id(t))
    except Exception:
        return Validation(False, ["SQL kapsamı çözülemedi."])
    relations = allowed_relations(spec)
    tables, domains = set(), set()
    for t in stmt.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            errors.append(f"Tablo fonksiyonu yasak: {t.sql(dialect='duckdb')[:80]}.")
            continue
        if not t.db and id(t) in cte_refs:
            continue
        if t.catalog:
            errors.append(f"Katalog belirtilen tablo yasak: {t.sql(dialect='duckdb')}.")
            continue
        rel = f"{t.db}.{t.name}".lower()
        if rel not in relations:
            errors.append(f"İzinli olmayan tablo: {rel}.")
            continue
        tables.add(rel)
        if relations[rel] != "shared":
            domains.add(relations[rel])

    if single_domain and len(domains) > 1:
        errors.append(
            f"Aynı sorguda iki veri seti var ({', '.join(sorted(domains))}); Olist ve REES46 birbirine bağlı değil."
        )

    if deny_columns:
        deny = {c.lower() for c in deny_columns}
        # Kısıtlı kolon sadece sayılabilir: count(...) / count(distinct ...) kimseyi ifşa etmez.
        # Seçmek, kırmak, filtrelemek ya da min/max gibi değer döndüren bir toplamada kullanmak yasak.
        exposed = sorted({c.name.lower() for c in stmt.find_all(exp.Column)
                          if c.name.lower() in deny and not _inside_count(c)})
        if exposed:
            errors.append(f"Bu rol şu kolonları göremez: {', '.join(exposed)}.")
        if _star_over_table(stmt):
            errors.append("Kısıtlı rolde gerçek bir tablodan 'select *' kullanılamaz.")
        if any(isinstance(n, exp.Columns) or (isinstance(n, exp.Anonymous) and n.name.lower() == "columns")
               for n in stmt.walk()):
            errors.append("Kısıtlı rolde columns(...) kullanılamaz.")
        # "select f from marts.fct_orders f" bütün satırı struct olarak döndürür.
        row_names = {t.alias_or_name.lower() for t in stmt.find_all(exp.Table)}
        row_names |= {t.name.lower() for t in stmt.find_all(exp.Table)}
        row_names |= {s.alias.lower() for s in stmt.find_all(exp.Subquery) if s.alias}
        row_names |= {c.alias_or_name.lower() for c in stmt.find_all(exp.CTE)}
        for c in stmt.find_all(exp.Column):
            if (not c.table and c.name.lower() in row_names) or (c.table and c.name.lower() == c.table.lower()):
                errors.append(f"Kısıtlı rolde bütün satır seçilemez: {c.sql()}.")
                break

    return Validation(not errors, errors, tables, domains)
