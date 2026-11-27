"""Metabase'i API ile kurar: yönetici kullanıcı, DuckDB veri kaynağı, grafikler, dashboard.

Kullanım (Metabase çalışırken, bkz. dashboard/docker-compose.yml):
    python scripts/setup_metabase.py

Tekrar çalıştırılabilir: aynı adlı dashboard ve grafikler varsa arşivleyip yeniden kurar.
Sonunda dashboard'un herkese açık (giriş gerektirmeyen) linkini yazar.

Yönetici bilgileri sadece yerel konteyner içindir: MB_ADMIN_EMAIL / MB_ADMIN_PASSWORD
ortam değişkenleriyle değiştirilebilir.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")

BASE = os.environ.get("MB_URL", "http://localhost:3000")
EMAIL = os.environ.get("MB_ADMIN_EMAIL", "admin@groundedsql.local")
PASSWORD = os.environ.get("MB_ADMIN_PASSWORD", "GroundedSQL-local-2026")
DB_NAME = "GroundedSQL dashboard"
DB_FILE = "/data/dashboard.duckdb"  # konteyner içindeki yol (docker-compose volume)
DASHBOARD = "GroundedSQL: sipariş ve davranış metrikleri"

session: str | None = None


def api(method: str, path: str, body=None):
    req = urllib.request.Request(BASE + path, method=method)
    req.add_header("Content-Type", "application/json")
    if session:
        req.add_header("X-Metabase-Session", session)
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(req, data, timeout=120) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path} -> {e.code}: {e.read().decode()[:500]}")


def wait_healthy() -> None:
    for _ in range(90):
        try:
            with urllib.request.urlopen(BASE + "/api/health", timeout=5) as r:
                if json.loads(r.read()).get("status") == "ok":
                    return
        except Exception:
            pass
        time.sleep(5)
    raise SystemExit(f"Metabase {BASE} adresinde açılmadı.")


def login() -> None:
    global session
    props = api("GET", "/api/session/properties")
    if not props.get("has-user-setup"):
        api("POST", "/api/setup", {
            "token": props["setup-token"],
            "user": {"email": EMAIL, "password": PASSWORD, "first_name": "GroundedSQL",
                     "last_name": "Admin", "site_name": "GroundedSQL"},
            "prefs": {"site_name": "GroundedSQL", "site_locale": "tr", "allow_tracking": False},
        })
        print("Yönetici kullanıcı oluşturuldu.")
    session = api("POST", "/api/session", {"username": EMAIL, "password": PASSWORD})["id"]


def ensure_database() -> int:
    dbs = api("GET", "/api/database")
    dbs = dbs["data"] if isinstance(dbs, dict) else dbs
    for d in dbs:
        if d["name"] == DB_NAME:
            db_id = d["id"]
            break
    else:
        db_id = api("POST", "/api/database", {
            "engine": "duckdb",
            "name": DB_NAME,
            "details": {"database_file": DB_FILE, "read_only": True},
        })["id"]
        print(f"Veri kaynağı eklendi (id={db_id}).")
    api("POST", f"/api/database/{db_id}/sync_schema")
    return db_id


# ---- grafikler ------------------------------------------------------------------------
def pct(*cols):
    return {json.dumps(["name", c]): {"number_style": "percent", "decimals": 1} for c in cols}


def brl(*cols):
    return {json.dumps(["name", c]): {"number_style": "currency", "currency": "BRL", "decimals": 0} for c in cols}


# Metabase 15'ten fazla kategorili grafiklerde fazlasını "Diğer" diye birleştirip
# değerlerini topluyor; oranlarda bu anlamsız bir sayı üretir. Sorguları 15 satırla
# sınırlıyoruz; bu ayar da (destekleyen sürümlerde) gruplamayı kapatır.
NO_OTHER = {"graph.max_categories_enabled": False}


def dec(cols, n):
    return {json.dumps(["name", c]): {"decimals": n} for c in cols}


ORDERS = "Olist, 2017-01 .. 2018-08"
REES = "REES46, Ekim 2019"

CARDS = [
    # (anahtar, başlık, açıklama, görünüm, sql, görselleştirme ayarları)
    ("k_gmv", "GMV", ORDERS, "scalar", "select gmv from orders_kpi",
     {"column_settings": brl("gmv")}),
    ("k_orders", "Sipariş", ORDERS, "scalar", "select order_count from orders_kpi", {}),
    ("k_aov", "Ortalama sepet", ORDERS, "scalar", "select average_order_value from orders_kpi",
     {"column_settings": brl("average_order_value")}),
    ("k_late", "Geç teslim oranı", ORDERS, "scalar", "select late_delivery_rate from orders_kpi",
     {"column_settings": pct("late_delivery_rate")}),
    ("k_review", "Ort. puan", ORDERS, "scalar", "select avg_review_score from orders_kpi",
     {"column_settings": dec(["avg_review_score"], 2)}),

    ("gmv_monthly", "Aylık GMV", "Kargo hariç ürün tutarı; iptal ve stok yok hariç.", "line",
     "select year_month as ay, gmv from orders_monthly order by 1",
     {"graph.dimensions": ["ay"], "graph.metrics": ["gmv"], "column_settings": brl("gmv"),
      "graph.x_axis.title_text": "Ay", "graph.y_axis.title_text": "GMV (R$)"}),
    ("late_state", "En çok siparişli 15 eyalette geç teslim oranı",
     "Teslim edilmiş siparişler, tarih bazında.", "row",
     "select customer_state as eyalet, late_delivery_rate as gec_teslim_orani "
     "from (select * from orders_by_state order by order_count desc limit 15) order by 2 desc",
     {"graph.dimensions": ["eyalet"], "graph.metrics": ["gec_teslim_orani"],
      "column_settings": pct("gec_teslim_orani"), **NO_OTHER}),
    ("review_delivery", "Teslim durumuna göre yorum puanı",
     "Geç teslim, ortalama puanı 4,3'ten 2,3'e düşürüyor.", "bar",
     "select case delivery_status when 'on_time' then 'Zamanında' when 'late' then 'Geç' "
     "else 'Teslim edilmedi' end as teslim, avg_review_score as ortalama_puan "
     "from review_by_delivery order by 2 desc",
     {"graph.dimensions": ["teslim"], "graph.metrics": ["ortalama_puan"],
      "column_settings": dec(["ortalama_puan"], 2), "graph.show_values": True}),
    ("category_gmv", "En yüksek GMV'li 10 kategori", ORDERS, "row",
     "select product_category as kategori, gmv from orders_by_category order by gmv desc limit 10",
     {"graph.dimensions": ["kategori"], "graph.metrics": ["gmv"], "column_settings": brl("gmv"), **NO_OTHER}),

    ("k_sessions", "Oturum", REES, "scalar", "select session_count from behavior_kpi", {}),
    ("k_conv", "Oturum dönüşüm oranı", REES, "scalar", "select session_conversion_rate from behavior_kpi",
     {"column_settings": pct("session_conversion_rate")}),
    ("k_abandon", "Sepet terk oranı", REES + "; sepet takibi bazı günlerde eksik", "scalar",
     "select cart_abandonment_rate from behavior_kpi", {"column_settings": pct("cart_abandonment_rate")}),
    ("funnel", "Huni: görüntüleme -> sepet -> satın alma", REES + "; olay sayıları", "funnel",
     "select 'Görüntüleme' as adim, sum(view_count) as olay from behavior_category_funnel "
     "union all select 'Sepete ekleme', sum(cart_count) from behavior_category_funnel "
     "union all select 'Satın alma', sum(purchase_count) from behavior_category_funnel",
     {"funnel.dimension": "adim", "funnel.metric": "olay"}),
    ("category_conv", "Kategoriye göre görüntülemeden satın almaya dönüşüm",
     "Görüntülenen ürünün aynı oturumda satın alınma oranı.", "row",
     "select category as kategori, view_to_purchase_rate as donusum from behavior_category_funnel "
     "where view_count >= 100000 order by 2 desc",
     {"graph.dimensions": ["kategori"], "graph.metrics": ["donusum"], "column_settings": pct("donusum"), **NO_OTHER}),
    ("daily_cart", "Günlük sepet / satın alma oranı",
     "Satın almalar dengeli; sepet olayları 14 günde yarı yarıya düşüyor (takip sorunu).", "line",
     "select date as gun, round(cart_count::double / purchase_count, 2) as sepet_satin_alma_orani "
     "from behavior_daily order by 1",
     {"graph.dimensions": ["gun"], "graph.metrics": ["sepet_satin_alma_orani"]}),
]

# Dashboard yerleşimi: 24 sütunluk ızgara. (anahtar ya da metin, satır, sütun, genişlik, yükseklik)
LAYOUT = [
    ("# Sipariş alanı: Olist (Brezilya pazaryeri, 2017-01 .. 2018-08)", 0, 0, 24, 1),
    ("k_gmv", 1, 0, 5, 3), ("k_orders", 1, 5, 5, 3), ("k_aov", 1, 10, 5, 3),
    ("k_late", 1, 15, 5, 3), ("k_review", 1, 20, 4, 3),
    ("gmv_monthly", 4, 0, 14, 7), ("review_delivery", 4, 14, 10, 7),
    ("late_state", 11, 0, 12, 9), ("category_gmv", 11, 12, 12, 9),
    ("# Davranış alanı: REES46 (çok kategorili online mağaza, Ekim 2019). İki veri seti birbirine bağlı değil.", 20, 0, 24, 1),
    ("k_sessions", 21, 0, 8, 3), ("k_conv", 21, 8, 8, 3), ("k_abandon", 21, 16, 8, 3),
    ("funnel", 24, 0, 8, 8), ("category_conv", 24, 8, 16, 8),
    ("daily_cart", 32, 0, 24, 6),
]


def archive_existing() -> None:
    for d in api("GET", "/api/dashboard/"):
        if d["name"] == DASHBOARD and not d.get("archived"):
            api("PUT", f"/api/dashboard/{d['id']}", {"archived": True})
    names = {c[1] for c in CARDS}
    for c in api("GET", "/api/card/"):
        if c["name"] in names and c.get("collection_id") is None and not c.get("archived"):
            api("PUT", f"/api/card/{c['id']}", {"archived": True})


def main() -> None:
    wait_healthy()
    login()
    db_id = ensure_database()
    api("PUT", "/api/setting/enable-public-sharing", {"value": True})
    archive_existing()

    card_ids = {}
    for key, name, desc, display, sql, viz in CARDS:
        card = api("POST", "/api/card", {
            "name": name,
            "description": desc,
            "display": display,
            "dataset_query": {"database": db_id, "type": "native", "native": {"query": sql}},
            "visualization_settings": viz,
        })
        card_ids[key] = card["id"]

    dash = api("POST", "/api/dashboard", {
        "name": DASHBOARD,
        "description": "metrics/metrics.yml tanımlarıyla hesaplanan özet tablolardan (scripts/export_dashboard_db.py).",
    })
    dashcards = []
    for i, (item, row, col, w, h) in enumerate(LAYOUT):
        dc = {"id": -(i + 1), "row": row, "col": col, "size_x": w, "size_y": h}
        if item in card_ids:
            dc.update(card_id=card_ids[item], visualization_settings={})
        else:
            dc.update(card_id=None, visualization_settings={
                "virtual_card": {"name": None, "display": "heading", "visualization_settings": {},
                                 "dataset_query": {}, "archived": False},
                "text": item.lstrip("# "),
            })
        dashcards.append(dc)
    api("PUT", f"/api/dashboard/{dash['id']}", {"dashcards": dashcards})
    uuid = api("POST", f"/api/dashboard/{dash['id']}/public_link")["uuid"]

    print(f"Dashboard: {BASE}/dashboard/{dash['id']}")
    print(f"Herkese açık link: {BASE}/public/dashboard/{uuid}")


if __name__ == "__main__":
    main()
