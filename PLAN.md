# GroundedSQL – Proje Planı (v2: gerçek veri)

Bir LLM ajanı, ham tablolar yerine **tanımlı metriklere** dayanarak iş sorularını SQL'e çeviriyor ve cevaplıyor.

**Ana fikir:** LLM SQL'i kendisi yazmıyor. Sadece hangi metrik, hangi kırılım ve hangi filtre gerektiğini seçiyor. SQL'i kod, metrik tanımından üretiyor.

**Her gün:** 1 saat SQL pratiği (DataLemur / LeetCode SQL 50).

---

## Ne değişti?

TPC-DS sentetik olduğu için iki gerçek veri setine geçiyoruz:

| Veri seti | Ne var | Boyut | Rolü |
|---|---|---|---|
| **Olist** | Pazaryeri: sipariş, müşteri, satıcı, ödeme, kargo, yorum | ~100 bin sipariş | Ana iş modeli |
| **REES46** (2019-Ekim) | Çok kategorili mağaza: görüntüleme, sepet, satın alma olayları | ~42 milyon satır | Davranış / huni modeli, ölçek |

İki veri seti **birbirine bağlanmıyor**. Bu bir sorun değil, avantaj: ajanın "bu iki veri birleştirilemez" diye doğru reddetmesi değerlendirme setinde ayrı bir kategori olacak.

## İlk 3 haftadan ne kalıyor?

- **Kalan:** klasör yapısı, dbt kurulumu, katman mantığı (staging → intermediate → marts), test kalıpları, incremental config, öğrendiğin her şey.
- **Değişen:** ham veri, staging modelleri, mart tabloları, model tasarımı.
- TPC-DS işini silme. `git checkout -b tpcds-archive` ile ayrı bir dala al, `main`'de yeni veriyle devam et.

---

## Hafta 1-3 ✅ Tamamlandı (TPC-DS üzerinde)

---

## Hafta 4 – Gerçek veriye geçiş

dbt'yi artık bildiğin için bu geçiş bir hafta sürer.

### 4.1 Veriyi indir

```bash
pip install kaggle
```
Kaggle'da Account → "Create New Token" ile `kaggle.json` indir, `C:\Users\<kullanıcı>\.kaggle\` içine koy.

```bash
kaggle datasets download -d olistbr/brazilian-ecommerce -p data/olist --unzip
kaggle datasets download -d mkechinov/ecommerce-behavior-data-from-multi-category-store -p data/rees46 --unzip
```
REES46 birkaç ay içeriyor, sadece `2019-Oct.csv` dosyasını kullan, diğerlerini sil (yer kaplar).
`.gitignore` dosyasına `data/` ekle.

### 4.2 Ham tablolara yükle – `scripts/load_raw.py`

```python
import glob, os
import duckdb

con = duckdb.connect("warehouse.duckdb")
con.execute("CREATE SCHEMA IF NOT EXISTS raw_olist; CREATE SCHEMA IF NOT EXISTS raw_rees;")

for path in glob.glob("data/olist/*.csv"):
    name = os.path.basename(path).replace("olist_", "").replace("_dataset.csv", "").replace(".csv", "")
    con.execute(f"CREATE OR REPLACE TABLE raw_olist.{name} AS SELECT * FROM read_csv_auto('{path}')")

# 42M satır: önce parquet'e çevir, sorgular çok hızlanır
con.execute("COPY (SELECT * FROM read_csv_auto('data/rees46/2019-Oct.csv')) TO 'data/rees46/2019-Oct.parquet' (FORMAT parquet)")
con.execute("CREATE OR REPLACE VIEW raw_rees.events AS SELECT * FROM 'data/rees46/2019-Oct.parquet'")

print(con.execute("SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema LIKE 'raw_%'").fetchall())
```

### 4.3 Model tasarımı (README'yi güncelle)

**Olist – sipariş alanı**

| Tablo | Grain | Not |
|---|---|---|
| `fct_order_items` | sipariş × ürün | fiyat, kargo ücreti, satıcı |
| `fct_orders` | sipariş | toplam ödeme, teslim süresi, geç mi, yorum puanı, durum |
| `dim_customer` | müşteri (SCD2) | şehir, eyalet |
| `dim_seller` | satıcı | şehir, eyalet |
| `dim_product` | ürün | kategori (İngilizce), ağırlık, boyut |
| `dim_date` | gün | yıl, ay, çeyrek, hafta sonu |

**REES46 – davranış alanı**

| Tablo | Grain | Not |
|---|---|---|
| `fct_events` | olay | view / cart / purchase, fiyat; **incremental** (güne göre) |
| `fct_sessions` | oturum | görüntüledi mi, sepete ekledi mi, satın aldı mı |
| `dim_rees_product` | ürün | kategori kodu, marka |

**SCD2 artık gerçek:** Olist'te aynı kişi (`customer_unique_id`) farklı siparişlerde farklı adreslerden alışveriş yapmış. Simülasyona gerek yok. Adres değişimlerini sipariş tarihine göre sıralayıp `valid_from` / `valid_to` kolonlarıyla SCD2 kur. README'de bunun gerçek veriden geldiğini vurgula.

**Dikkat edilecek gerçek veri sorunları** (mülakatta anlatacağın hikâyeler):
- Olist'te bazı siparişlerin teslim tarihi boş (iptal, yolda). Teslim metriklerinde nasıl ele aldığını yaz.
- Kategori adları Portekizce. Çeviri tablosuyla birleştir, eşleşmeyenleri `unknown` yap.
- REES46'da `category_code` ve `brand` kolonlarının bir kısmı boş.
- REES46'da aynı olay birden fazla kez kaydedilmiş olabilir. Kontrol et, varsa tekilleştir.

### 4.4 dbt

- [x] TPC-DS modellerini `tpcds-archive` dalına al
- [x] `staging/olist/` ve `staging/rees/` altında staging modelleri
- [x] Yukarıdaki mart tablolarını kur (+ `fct_session_products`, bkz. docs/model.md karar 10)
- [x] `fct_events` incremental
- [x] `dim_customer` için SCD2
- [x] Testler: anahtarlar `unique` / `not_null`, `relationships`, kendi testlerin (fiyat negatif olamaz, teslim tarihi sipariş tarihinden önce olamaz, `event_type` sadece view/cart/purchase olabilir)
- [x] `dbt build` hatasız, `dbt docs generate` çalışıyor

**Hafta sonu çıktısı:** Gerçek veri üzerinde test edilmiş iki alanlı model.

---

## Hafta 5 – Metrik katmanı, dashboard ve BAŞVURU

**`metrics/metrics.yml`** – her metriğe `domain` ekle, ajan iki alanı karıştırmasın:

```yaml
metrics:
  - name: gmv
    domain: orders
    description: Toplam ürün satış tutarı (kargo hariç)
    model: fct_order_items
    expression: sum(price)
    time_column: order_date
    dimensions: [product_category, seller_state, customer_state]

  - name: late_delivery_rate
    domain: orders
    description: Tahmini tarihten sonra teslim edilen siparişlerin oranı (teslim edilmemişler hariç)
    model: fct_orders
    expression: avg(case when is_late then 1.0 else 0 end)
    filter: delivered_date is not null
    time_column: order_date
    dimensions: [seller_state, customer_state, product_category]

  - name: view_to_purchase_rate
    domain: behavior
    description: Ürün görüntüleyen oturumların satın almayla biten oranı
    model: fct_sessions
    expression: avg(case when has_purchase then 1.0 else 0 end)
    filter: has_view
    time_column: session_date
    dimensions: [category, brand]
```

**Önerilen metrikler (toplam 12-15)**
- Sipariş alanı: GMV, sipariş sayısı, ortalama sepet, kargo ücreti payı, ortalama teslim günü, geç teslim oranı, ortalama yorum puanı, iptal oranı, aktif satıcı sayısı
- Davranış alanı: görüntüleme, sepete ekleme, satın alma sayısı, görüntülemeden satın almaya dönüşüm, sepet terk oranı

**Dashboard:** Metabase (Docker) ya da Looker Studio. Örnek: aylık GMV, eyalet bazında geç teslim oranı, kategori bazında dönüşüm hunisi.

- [x] `metrics.yml` hazır
- [x] Dashboard ekran görüntüsü README'de
- [ ] **Başvuruyu yap.** CV'ye sadece bitmiş kısımları yaz.

---

## Hafta 6 – LangGraph ajanı

```bash
pip install langgraph langchain-groq sqlglot pyyaml
```
LLM: **Groq** (ücretsiz, kart istemiyor). Anahtar `.env` dosyasında.

**Akış (`agent/graph.py`)**
```
soru
 → [anla]       LLM: metrik, kırılım, filtre, tarih aralığı (yapılandırılmış çıktı)
 → [netleştir]  belirsizse soru sorar
 → [derle]      compiler.py: metrics.yml'den SQL üretir (LLM yok)
 → [doğrula]    validator.py: sadece SELECT, izinli tablolar, rol kontrolü,
                aynı sorguda iki domain varsa durdurur
 → [maliyet]    EXPLAIN ile kontrol
 → [çalıştır]   read_only bağlantı
 → [açıkla]     LLM: sonucu sade dille anlatır
```

**Kurallar**
- Tanımsız metrik → uydurmaz, en yakın metrikleri önerir.
- İki alanı birleştiren soru ("satıcı bazında sepet terk oranı") → "bu iki veri birbirine bağlı değil" der.
- Veri dönemi dışındaki soru (Olist 2016-2018, REES46 Ekim 2019) → bunu söyler, boş tablo döndürmez.

**`agent/baseline.py`:** Karşılaştırma için düz text-to-SQL, bilerek basit.

- [x] 10 soruyu iki ajanla elle dene
- [x] `compiler.py` ve `validator.py` için pytest

---

## Hafta 7 – Değerlendirme seti

**`eval/questions.jsonl`** – 100 civarı soru:
```json
{"id": 1, "question": "2017'de geç teslim oranı en yüksek eyalet hangisi?", "category": "basit", "lang": "tr", "expected_sql": "select ..."}
```

**Kategoriler** (her birinden en az 10)
- basit
- tarih aralığı ("2017'nin son çeyreği", "kara cuma haftası")
- belirsiz kelime ("en iyi satıcı" → netleştirme beklenir)
- çok tablolu (sipariş + yorum + ürün)
- tanımsız metrik (red beklenir)
- **iki alanı birleştiren soru (red beklenir)**
- **veri dönemi dışı (uyarı beklenir)**
- Türkçe / İngilizce

**`eval/run_eval.py`:** SQL metnini değil, **sonuçları** karşılaştır. Doğruluk, gecikme ve token kullanımını iki ajan için ölç.

**README tablosu**

| | Düz text-to-SQL | GroundedSQL |
|---|---|---|
| Genel doğruluk | %? | %? |
| Belirsiz sorular | %? | %? |
| Tanımsız metrikte doğru red | %? | %? |
| Alanlar arası soruda doğru red | %? | %? |
| Ortalama gecikme | ? sn | ? sn |

---

## Hafta 8 – Güvenlik ve API

**`policies/roles.yml`**
```yaml
roles:
  analyst:
    deny_columns: []
  seller_team:
    deny_columns: [customer_unique_id, customer_zip_code_prefix, user_id]
```
Değerlendirme setine 5-10 rol sorusu ekle.

**`api/main.py`:** `POST /ask` → `{ "question": "...", "role": "analyst" }`. Cevapta sonuç, SQL, kullanılan metrik, süre.

**`app/ui.py`:** Streamlit. Soru kutusu, rol seçimi, sonuç tablosu, "SQL'i göster".

---

## Hafta 9 – CI/CD ve yayın

**CI (`.github/workflows/ci.yml`)**
- Olist'in tamamı küçük, direkt kullan. REES46 yerine `tests/fixtures/` altına 10 bin satırlık bir örnek koy.
- `dbt build`, `pytest`, değerlendirmenin 20 sorusu (Groq anahtarı GitHub Secrets'ta).

**Yayın:** Render (ücretsiz). Demo için Olist + REES46'nın birkaç günlük kesiti, yoksa dosya çok büyük olur.

---

## Hafta 10 – Toparlama ve mülakat hazırlığı

**README**
- [ ] Tek cümle açıklama + demo linki + GIF
- [x] Mimari şema
- [x] Model tasarımı ve gerçek veri sorunlarını nasıl çözdüğün
- [ ] Karşılaştırma tablosu
- [x] Veriden bulduğun 2-3 ilginç sonuç (ör. "geç teslim edilen siparişlerde yorum puanı ortalama X puan düşüyor")
- [x] "Neleri farklı yapardım"

**Mülakat**
- [x] Canlı SQL: window function, CTE, gaps & islands, huni sorguları
- [x] Model tasarlama vakası: "Trendyol Go için sipariş modeli kur"
- [x] Proje anlatımı: problem → neden metrik katmanı → sonuç (rakamla) → zorluklar
- [x] SCD, incremental, fact/dim, grain kavramlarını tek cümleyle anlatmak

---

## Vakit yetmezse

1. Olist modeli + metrik katmanı + ajan
2. Karşılaştırmalı değerlendirme
3. REES46 davranış alanı
4. API, demo, güvenlik, CI

REES46'yı en sona bırakabilirsin. Olist tek başına da gerçek ve anlatılabilir bir proje.
