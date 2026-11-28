"""metrics.yml'yi LLM'e verilecek katalog metnine çevirir; boyut değerlerini doğrular."""
import difflib
import re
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


def first_sentence(text: str, limit: int = 110) -> str:
    text = " ".join(text.split())
    # Cümle sonu: nokta + boşluk + büyük harf; "ör. sao paulo" gibi kısaltmalarda kesme.
    m = re.search(r"(?<!ör)\. (?=[A-ZÇĞİÖŞÜ])", text)
    text = text[: m.start() + 1] if m and m.start() < limit else text
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def catalog_text(spec: dict) -> str:
    """Planlayıcı için sıkıştırılmış katalog.

    Groq ücretsiz katmanında token/dakika ve token/gün sınırlı; katalog soru başına
    harcanan token'ın çoğu. Bu yüzden:
    - metrik uyarılarından sadece başka bir metriğe yönlendirenler (planı değiştirenler)
      var; diğerleri derleyiciden açıklama adımına gidiyor,
    - tekrar eden boyut listeleri bir kez tanımlanıp adla anılıyor,
    - açıklamalar ilk cümleyle sınırlı.
    """
    metric_names = {m["name"] for m in spec["metrics"]}
    out = ["## Veri setleri"]
    for name, d in spec["domains"].items():
        out.append(f"- {name}: {first_sentence(d['description'], 140)} Veri {d['data_start']}..{d['data_end']}, "
                   f"sürekli {d['reliable_start']}..{d['reliable_end']}.")
        for c in d.get("caveats", []):
            out.append(f"  ! {c}")
    out.append("İki veri seti birbirine bağlı değil (ortak müşteri, ürün, dönem yok).")

    # Tekrar eden boyut listeleri: D1, D2 ...
    groups: dict[tuple, str] = {}
    for m in spec["metrics"]:
        key = tuple(m["dimensions"])
        if len(key) >= 3 and key not in groups and sum(tuple(x["dimensions"]) == key for x in spec["metrics"]) > 1:
            groups[key] = f"D{len(groups) + 1}"
    out.append("\n## Boyut grupları")
    for key, g in groups.items():
        out.append(f"{g} = {', '.join(key)}")

    out.append("\n## Metrikler (ad [domain] etiket: anlam | eş anlamlılar | boyutlar)")
    for m in spec["metrics"]:
        dims = groups.get(tuple(m["dimensions"])) or ", ".join(m["dimensions"]) or "-"
        line = (f"- {m['name']} [{m['domain']}] {m['label']}: {first_sentence(m['description'])} "
                f"| {', '.join(m['synonyms'][:6])} | {dims}")
        hints = [c for c in m.get("caveats", []) if any(n in c for n in metric_names - {m["name"]})]
        out.append(line + "".join(f" (! {h})" for h in hints))

    out.append("\n## Boyutlar")
    for name, d in spec["dimensions"].items():
        line = f"- {name} [{d['domain']}]: {first_sentence(d['description'], 90)}"
        if name in LISTED_DIMENSIONS:
            line += f" Değerler: {', '.join(dimension_values(name))}"
        out.append(line)
    out.append("\n## Zaman boyutları (her metrikte): "
               + "; ".join(f"{n} ({d['description']})" for n, d in spec["time_dimensions"].items()))
    return "\n".join(out)
