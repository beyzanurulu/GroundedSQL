"""metrics.yml'yi LLM'e verilecek katalog metnine çevirir; boyut değerlerini doğrular."""
import difflib
from functools import lru_cache

from agent.compiler import dimension_column, load_spec
from agent.executor import connection

# Değerleri prompt'a yazılacak kadar az olan boyutlar.
LISTED_DIMENSIONS = ["customer_state", "seller_state", "product_category", "order_status",
                     "delivery_status", "payment_type", "category"]
# Metin değerli zaman boyutları: yazımı ('monday', '2017-q4') veritabanındakine çevrilir.
TEXT_TIME_DIMENSIONS = {"day_of_week", "year_quarter", "year_month"}


@lru_cache(maxsize=None)
def dimension_values(name: str) -> tuple[str, ...]:
    """Boyutun veritabanındaki farklı değerleri (metin olarak)."""
    spec = load_spec()
    col = dimension_column(spec, name)
    alias, column = col.split(".", 1)
    if alias == "dim_date":
        relation = spec["models"]["dim_date"]["relation"]
    elif alias == "f":
        model = spec["dimensions"][name]["models"][0]
        relation = spec["models"][model]["relation"]
    else:
        relation = spec["models"][alias]["relation"]
    rows = connection().cursor().execute(
        f"select distinct cast({column} as varchar) from {relation} where {column} is not null order by 1"
    ).fetchall()
    return tuple(r[0] for r in rows)


def normalize_filters(spec: dict, filters):
    """Filtre değerlerini veritabanındaki yazımına çevirir ('sp' -> 'SP').

    Döner: (düzeltilmiş filtreler, sorunlar). Sorun = (boyut, değer, en yakın değerler):
    veritabanında hiç olmayan değer.
    """
    fixed, problems = [], []
    for f in filters:
        checkable = f.dimension in spec["dimensions"] or f.dimension in TEXT_TIME_DIMENSIONS
        if not checkable or f.op not in ("=", "!=", "in", "not in"):
            fixed.append(f)
            continue
        known = dimension_values(f.dimension)
        lower = {v.lower(): v for v in known}
        values = []
        for v in f.values:
            if v in known:
                values.append(v)
            elif v.lower() in lower:
                values.append(lower[v.lower()])
            else:
                values.append(v)
                close = difflib.get_close_matches(v.lower(), list(lower), n=3, cutoff=0.5)
                problems.append((f.dimension, v, [lower[c] for c in close]))
        fixed.append(f.model_copy(update={"values": values}))
    return fixed, problems


def catalog_text(spec: dict) -> str:
    out = ["## Veri setleri (domain)"]
    for name, d in spec["domains"].items():
        out.append(
            f"- {name}: {' '.join(d['description'].split())} Veri dönemi {d['data_start']} .. {d['data_end']}, "
            f"sürekli veri {d['reliable_start']} .. {d['reliable_end']}."
        )
        for c in d.get("caveats", []):
            out.append(f"  - uyarı: {c}")
    out.append("Bu iki veri seti birbirine bağlı değil: ortak müşteri, ürün ya da dönem yok.")

    out.append("\n## Metrikler")
    for m in spec["metrics"]:
        out.append(f"- {m['name']} [{m['domain']}] {m['label']}: {' '.join(m['description'].split())}")
        out.append(f"  eş anlamlılar: {', '.join(m['synonyms'])}")
        out.append(f"  boyutlar: {', '.join(m['dimensions']) or '(sadece zaman boyutları)'}")
        for c in m.get("caveats", []):
            out.append(f"  uyarı: {c}")

    out.append("\n## Boyutlar")
    for name, d in spec["dimensions"].items():
        line = f"- {name} [{d['domain']}]: {' '.join(d['description'].split())}"
        if name in LISTED_DIMENSIONS:
            line += f" Değerler: {', '.join(dimension_values(name))}"
        out.append(line)
    out.append("\n## Zaman boyutları (her metrikte kullanılabilir)")
    for name, d in spec["time_dimensions"].items():
        out.append(f"- {name}: {d['description']}")
    return "\n".join(out)
