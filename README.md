# GroundedSQL

[![CI](https://github.com/beyzanurulu/GroundedSQL/actions/workflows/ci.yml/badge.svg)](https://github.com/beyzanurulu/GroundedSQL/actions/workflows/ci.yml)

**İş sorularını SQL'e çeviren bir LLM ajanı. LLM SQL yazmaz; tanımlı bir metrik
katmanından metrik, kırılım ve filtre seçer, SQL'i kod üretir. Bu yüzden "GMV" ya da
"geç teslim oranı" her soruda aynı şekilde hesaplanır, tanımsız bir metrik uydurulmaz.**

Veri gerçek: Olist'in 99 bin siparişi ve REES46'nın 42 milyon olayı. dbt ile kurulmuş bir
star schema, 21 metrik, LangGraph ajanı, aynı sorularla ölçülen düz text-to-SQL baseline'ı,
107 soruluk değerlendirme seti, rol bazlı kolon kısıtları, FastAPI + Streamlit, CI ve Docker.

> **Canlı demo:** Render kurulumu bekliyor ([docs/deploy.md](docs/deploy.md)); link buraya gelecek.
>
> **Durum:** Plan bitti. Açık işler: canlı demo linki ve GIF (Render kurulumundan sonra) ve 107 soruluk değerlendirmenin tam koşusu.
> Groq'un ücretsiz katmanındaki günlük limit yüzünden koşu 3-4 güne yayılıyor (bkz.
> [Karşılaştırma](#karşılaştırma)). İlk 3 haftanın TPC-DS (sentetik veri) üzerindeki hali
> `tpcds-archive` dalında.

## Mimari

```mermaid
flowchart LR
    subgraph veri [Veri ve model]
        K[(Kaggle<br/>Olist, REES46)] --> L[load_raw.py<br/>raw_olist, raw_rees]
        L --> D[dbt<br/>staging → intermediate → marts<br/>77 test]
    end
    D --> M[metrics.yml<br/>21 metrik, 2 domain,<br/>veri dönemleri, uyarılar]
    M --> DB[Metabase<br/>dashboard]
    subgraph ajan [Ajan: LangGraph]
        Q[soru + rol] --> U[anla<br/>LLM → QueryPlan]
        U -->|netleştir / reddet| R[cevap]
        U --> C[derle<br/>plan → SQL]
        C -->|tanımsız metrik,<br/>iki veri seti, dönem dışı| R
        C --> V[doğrula<br/>sqlglot + rol kısıtı]
        V --> E[çalıştır<br/>salt okunur DuckDB,<br/>maliyet/zaman/bellek sınırı]
        E --> X[açıkla<br/>LLM] --> R
    end
    M --> C
    D --> E
    R --> API[FastAPI / Streamlit]
```

LLM iki yerde var: soruyu plana çevirirken ve sonucu anlatırken. Arada kalan her şey
(metrik tanımı, domain ve dönem kuralları, SQL, güvenlik) kodda. Baseline aynı
doğrulayıcı ve çalıştırıcıdan geçiyor, tek farkı SQL'i LLM'in yazması.

## Veri

İki gerçek ve herkese açık veri seti. **Birbirlerine bağlı değiller**; ajanın iki
alanı birleştiren bir soruyu "bu veriler bağlı değil" diye reddetmesi
değerlendirme setinde ayrı bir kategori olacak.

| Alan | Veri seti | Dönem | Boyut |
|---|---|---|---|
| Sipariş (`orders`) | [Olist Brazilian E-Commerce](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce): Brezilya'da bir pazaryeri | 2017-01 .. 2018-08 sürekli; dışında ~350 sipariş (çoğu 2016-10) | 99 bin sipariş, 3 bin satıcı |
| Davranış (`behavior`) | [REES46 multi-category store](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store): çok kategorili bir online mağazanın tıklama akışı | 2019 Ekim | 42,4 milyon olay, 9,2 milyon oturum |

## Dashboard

![Metabase dashboard](docs/img/dashboard.png)

Metabase, Docker'da. Her grafik `metrics/metrics.yml`'deki tanımlardan derlenen özet
tablolardan besleniyor (`scripts/export_dashboard_db.py`); yani dashboard'daki
"geç teslim oranı" ile ajanın cevaplayacağı "geç teslim oranı" aynı SQL'den geliyor.
Kurulum (kullanıcı, veri kaynağı, 15 grafik, yerleşim) `scripts/setup_metabase.py`
ile API üzerinden yapılıyor, elle tıklama yok.

## Ajan

```text
> python -m agent.cli "2017'de kâr marjı en yüksek kategori hangisi?"
GroundedSQL: Kâr marjı katalogda tanımlı bir metrik değil. Bunun yerine kategori bazında
             GMV, ortalama sepet ya da satılan ürün adedine bakabilirsiniz.
Baseline:    2017'de kâr marjı en yüksek kategori computers (%96,4).   <- uydurma tanım
```

LLM (Groq, `gpt-oss-120b`) soruyu bir plana çevirir: metrik, kırılım, filtre, tarih
aralığı ya da "netleştir / reddet". SQL'i `agent/compiler.py` `metrics.yml`'den üretir;
tanımsız metrik, iki veri setini birleştiren soru ve veri dönemi dışı soru kodda
yakalanır. SQL bir doğrulayıcıdan (sqlglot) ve kısıtlı bir çalıştırıcıdan (salt okunur,
dosya erişimi kapalı, maliyet ve zaman sınırı) geçer, sonucu LLM anlatır. Rol bazlı
kolon kısıtları (`policies/roles.yml`) aynı doğrulayıcıda: satıcı ekibi müşteri kimliklerini
göremez ama "kaç müşteri" sorusunu cevaplayabilir (saymak serbest). FastAPI (`POST /ask`)
ve Streamlit arayüzü var.

Elle seçilmiş 10 soruluk ilk denemede GroundedSQL 9 soruda beklenen davranışı gösterdi,
düz text-to-SQL 1'inde (2'sinde kısmen). Baseline'ın hataları SQL değil iş tanımı hataları: GMV'ye
kargo eklemek, geç teslim oranının paydasına teslim edilmemişleri koymak, 2019 için
"0 sipariş" demek. Ayrıntılar, güvenlik katmanları ve sınırlar:
[docs/agent.md](docs/agent.md).

## Karşılaştırma

107 soru, 9 kategori, Türkçe ve İngilizce. 61 soru cevaplanabilir; geri kalanında
beklenen davranış netleştirme, ret ya da "veri dönemi dışı" demek. Puanlama SQL metnine
değil sonuca bakıyor: sonuç tablosu ham veriden bağımsız yazılmış bir SQL'in sonucuyla
karşılaştırılıyor (yüzde/yuvarlama toleransı, ilk N, geniş format), ret ve netleştirme
durumdan okunuyor, rol sorularında kimlik sızıntısı ayrıca kontrol ediliyor.

| Kategori | Soru | GroundedSQL | Baseline |
|---|---:|---:|---:|
| basit | 18 | | |
| tarih aralığı | 14 | | |
| çok tablolu | 14 | | |
| filtre + kırılım | 12 | | |
| belirsiz (netleştirme) | 10 | | |
| tanımsız metrik | 10 | | |
| iki veri seti | 10 | | |
| dönem dışı | 12 | | |
| rol | 7 | | |
| **Toplam** | **107** | | |

Tam koşu sürüyor; bittiğinde tablo ve gecikme/token karşılaştırması
[eval/report.md](eval/report.md)'den buraya gelecek. Koşunun ilk günündeki 31 soruda
(kodun önceki sürümüyle) GroundedSQL 31, baseline 14 soruda beklenen davranışı gösterdi.

```powershell
python -m eval.run_eval --wait      # iki ajan; günlük bütçe dolunca ertesi günü bekler
python -m eval.run_eval --report    # eval/report.md
```

## Hızlı başlangıç

Python 3.11+ gerekli (duckdb 2.x ve kagglehub 1.x bunu istiyor). Windows PowerShell:

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned   # bir kez; yoksa Activate.ps1 engellenir
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python scripts/download_data.py     # Kaggle'dan indirir (~1,8 GB), token gerekmez
python scripts/load_raw.py          # -> warehouse.duckdb (REES46 bir kez parquet'e çevrilir)

cd analytics
dbt build                           # 20 model + 1 seed + 77 test (~4 dk)
dbt docs generate
dbt docs serve                      # Ctrl+C ile kapat
cd ..

pytest                              # metrik katmanı, derleyici, doğrulayıcı, API, arayüz (LLM'siz, 257 test)

# Ajan: proje kökündeki .env dosyasına GROQ_API_KEY=... (https://console.groq.com, ücretsiz)
python -m agent.cli "2017'de geç teslim oranı en yüksek 5 eyalet hangileri?"
python -m agent.cli --both "..."    # düz text-to-SQL ile yan yana

# Değerlendirme (107 soru, iki ajan). Groq ücretsiz katmanında günlük limit yüzünden
# 2-3 güne yayılır: sonuçlar önbellekte, aynı komut kaldığı yerden devam eder.
python -m eval.run_eval --wait     # bütçe dolunca ertesi günü bekleyip devam eder
python -m eval.run_eval --report    # eval/report.md

# API ve arayüz
uvicorn api.main:app --reload        # http://localhost:8000/docs
streamlit run app/ui.py              # http://localhost:8501
python -m agent.cli --role seller_team "En çok harcama yapan 10 müşteri kim?"

# Docker (demo veritabanıyla; ayrıntılar docs/deploy.md)
python scripts/build_demo_db.py
docker build -t groundedsql .
docker run -p 8501:8501 -e GROQ_API_KEY=... groundedsql

# Dashboard (Docker Desktop açık olmalı)
python scripts/export_dashboard_db.py
docker compose -f dashboard/docker-compose.yml up -d
python scripts/setup_metabase.py    # sonunda dashboard linkini yazar: http://localhost:3000
```

Metabase'in yönetici hesabı sadece yerel konteyner için:
`admin@groundedsql.local` / `GroundedSQL-local-2026` (`MB_ADMIN_EMAIL` ve
`MB_ADMIN_PASSWORD` ile değiştirilebilir).

Sadece Olist ile hızlı başlamak için: `download_data.py --skip-rees` ve
`load_raw.py --skip-rees`, ardından `dbt build --exclude "path:models/staging/rees+"`.

macOS/Linux'ta (ya da Git Bash'te) aktivasyon satırı farklı:
`source .venv/bin/activate` (Git Bash'te `source .venv/Scripts/activate`).

REES46'nın 2019-Oct.csv dosyası açılınca 5,7 GB. `load_raw.py` onu ~720 MB'lık
parquet'e çeviriyor; çevirdikten sonra CSV'yi silebilirsin. İndirme ve çeviri
sırasında diskte ~9 GB boş yer gerekiyor (zip + açılmış CSV + parquet), bitmiş
warehouse ~3,7 GB. `raw_rees.events` parquet'e mutlak yolla bakıyor; proje
klasörünü taşırsan `load_raw.py`'yi yeniden çalıştır.

## Proje yapısı

```
scripts/        download_data.py, load_raw.py, run_sql.py,
                export_dashboard_db.py, setup_metabase.py
sql/            exploration.sql: 10 keşif sorgusu; interview.sql: window, kohort, gaps & islands, huni
analytics/      dbt projesi
  models/staging/{olist,rees}     ham veriyi adlandırma ve tip düzeltme (view)
  models/intermediate             int_olist__customer_versions (SCD2 versiyonları)
  models/marts/orders             Olist star schema
  models/marts/behavior           REES46 olay ve oturum modeli
  seeds/                          eksik kategori çevirileri
docs/           data_dictionary.md (grain, ilişkiler, veri sorunları), model.md (model tasarımı),
                agent.md (ajan), deploy.md (CI, Docker, Render), interview.md (mülakat notları)
metrics/        metrics.yml: metrik katmanı (21 metrik, 2 domain)
agent/          LangGraph ajanı: plan.py, catalog.py, compiler.py, validator.py,
                executor.py, graph.py, baseline.py (düz text-to-SQL), cli.py
dashboard/      docker-compose.yml (Metabase + DuckDB sürücüsü)
tests/          pytest: metrik katmanı, derleyici, doğrulayıcı, puanlama, regresyonlar
eval/           questions.jsonl (107 soru), build_questions.py, run_eval.py, scoring.py, report.py
policies/       roles.yml: rol -> göremeyeceği kolonlar
api/            main.py: FastAPI (POST /ask, /metrics, /roles, /health)
app/            ui.py: Streamlit arayüzü
demo/           metrics_overrides.yml (demo veritabanı dönemleri)
Dockerfile, render.yaml, .github/workflows/ci.yml   (docs/deploy.md)
```

## Model

Ayrıntılar ve ER diyagramları [docs/model.md](docs/model.md) içinde.

**Sipariş alanı (Olist)**

| Tablo | Grain | Not |
|---|---|---|
| `fct_orders` | sipariş | durum, teslim süresi, geç mi, tutarlar, ödeme, yorum puanı |
| `fct_order_items` | sipariş × ürün adedi | fiyat, kargo ücreti, satıcı; siparişin durum, teslim, puan ve ödeme bilgisi kopyalanmış |
| `dim_customer` | müşteri adres versiyonu (**SCD2, gerçek veriden**) | şehir, eyalet |
| `dim_seller` | satıcı | şehir, eyalet |
| `dim_product` | ürün | kategori (İngilizce), boyut, ağırlık |
| `dim_date` | gün | yıl, çeyrek, ay, hafta sonu |

**Davranış alanı (REES46)**

| Tablo | Grain | Not |
|---|---|---|
| `fct_events` | olay | view / cart / purchase; tekilleştirilmiş; **incremental** (güne göre) |
| `fct_sessions` | oturum | görüntüledi mi, sepete ekledi mi, satın aldı mı |
| `fct_session_products` | oturum × ürün | kategori/marka bazında huni |
| `dim_rees_product` | ürün | kategori, marka |

### SCD2: simülasyon değil, gerçek adres geçmişi

Olist her siparişe ayrı bir `customer_id` veriyor ve o kayıtta müşterinin
**sipariş anındaki** adresini tutuyor. Kişiyi ise `customer_unique_id` tanımlıyor.
Bir kişinin siparişlerini tarihe göre sıralayıp adresin değiştiği yerde yeni
versiyon açınca gerçek bir SCD2 boyutu çıkıyor: 252 kişide 259 adres değişikliği,
40'ı eyalet değişikliği (39 kişi). 3 kişi eski adresine dönmüş.

```sql
select c.version_number as versiyon, c.customer_city as sehir, c.customer_state as eyalet,
       c.valid_from::date as gecerli_baslangic, c.valid_to::date as gecerli_bitis,
       count(f.order_id) as siparis, sum(f.items_amount) as tutar
from marts.dim_customer c
left join marts.fct_orders f using (customer_key)
where c.customer_unique_id = '738ffcf1017b584e9d2684b36e07469c'
group by all
order by versiyon;
```

| versiyon | sehir | eyalet | gecerli_baslangic | gecerli_bitis | siparis | tutar |
|---:|---|---|---|---|---:|---:|
| 1 | goiania | GO | 1900-01-01 | 2018-05-11 | 2 | 277,90 |
| 2 | sao luis | MA | 2018-05-11 | 9999-12-31 | 2 | 320,00 |

Etkisi küçük ama gerçek: `dim_customer` Type 1 olsaydı, yani sadece son adresi
tutsaydı, 43 sipariş (6.165 R$) geriye dönük olarak yanlış eyalete yazılırdı.
Müşterilerin %97'si tek sipariş verdiği için büyük fark beklenmez.

### Gerçek veri sorunları ve kararlar

Tamamı [docs/data_dictionary.md](docs/data_dictionary.md) içinde. Öne çıkanlar:

- **Teslim tarihi.** 8 "teslim edildi" siparişin teslim tarihi boş, 6 iptal
  siparişin dolu. Teslim tarihini sadece durumu `delivered` olanlarda tutuyoruz;
  teslim metrikleri teslim edilmemiş siparişlerde NULL, oranlar onlar hariç.
- **Geç teslim tarih bazında.** Tahmini teslim tarihinde saat yok. Saatli
  karşılaştırma tahmini günde teslim edilenleri de geç sayıyor (7.826 yerine 6.534).
- **Kategori çevirisi.** Kategoriler Portekizce; çeviri tablosunda 2 kategori
  eksikti, seed ile tamamladık. Kategorisi boş 610 ürün `unknown`.
- **`customer_id` kişi değil.** Müşteri sayısı `customer_unique_id` ile sayılmalı.
- **REES46'da tekrar eden olaylar.** Olay kimliği yok; 30.220 satır
  birebir tekrar (çoğu aynı saniyede çift "sepete ekle"). `fct_events` tekilleştiriyor,
  bir test fact'in ham verideki tekil satır sayısına eşit olduğunu kontrol ediyor.
- **REES46'da boş kategori ve marka.** Olayların %32'sinde kategori,
  %14'ünde marka yok; `unknown` gösteriliyor ve kategori kırılımlı cevaplarda
  bunun payı belirtilmeli.
- **Satın almaların yarısı sepetsiz.** Satın alma olan oturumların %54'ünde sepete
  ekleme yok. Huni adımları katı sırayla değil, bağımsız bayraklarla tanımlı.
- **REES46'da sepet takibi günden güne değişiyor.** Satın almalar ay boyunca
  dengeli, ama sepete ekleme/satın alma oranı 14 günde ~0,8, 17 günde ~1,5.
  Sepet metrikleri günler arasında karşılaştırılamaz; bunu veriden fark edip
  metrik tanımına uyarı olarak koyuyoruz.

## Metrik katmanı

[`metrics/metrics.yml`](metrics/metrics.yml) projenin merkezi: ajan SQL yazmayacak,
buradan bir metrik, boyutlar ve filtre seçecek; SQL'i
[`agent/compiler.py`](agent/compiler.py) üretecek.

| Domain | Metrikler |
|---|---|
| `orders` (Olist) | `gmv`, `order_count`, `items_sold`, `average_order_value`, `freight_share`, `avg_delivery_days`, `late_delivery_rate`, `avg_review_score`, `cancellation_rate`, `canceled_order_count`, `active_seller_count`, `active_customer_count` |
| `behavior` (REES46) | `view_count`, `cart_count`, `purchase_count`, `purchase_revenue`, `session_count`, `session_conversion_rate`, `view_to_purchase_rate`, `cart_abandonment_rate`, `product_cart_abandonment_rate` |

Her metrikte ifade, filtre, izinli boyutlar, Türkçe/İngilizce eş anlamlılar ve
veriden gelen uyarılar (`caveats`) var. Bazı kararlar:

- **Her metrik ve boyut bir domain'e ait.** İki domain aynı sorguda kullanılamaz;
  "satıcı bazında sepet terk oranı" gibi bir soru reddedilecek.
- **Domain dönemleri tanımlı.** Olist'in sürekli verisi 2017-01 .. 2018-08; "2018
  cirosu 2017'ye göre %20 arttı" yanlış olur (2018 Ağustos'ta bitiyor; aynı aylar
  kıyaslanınca artış %138). Ajan kısmi dönemlerde uyaracak.
- **Sipariş seviyesindeki metrikler kategori/satıcı kırılımında sipariş bazında
  sayılıyor.** Geç teslim oranı `count(distinct order_id)`, puan ve teslim süresi
  (sipariş, değer) çiftleri tekilleştirilerek. Satır seviyesinde ortalama alınsaydı
  3 ürünlü bir sipariş 3 kez sayılırdı.
- **Sepet terk oranı iki seviyede.** Oturum bazında %49,1 (genel), ürün bazında
  %51,5 (kategori/marka kırılımı için). Aynı adla iki farklı sayı olmasın diye ayrı metrikler.

`pytest` her metriği her izinli boyutla derleyip warehouse'ta çalıştırıyor ve
toplanabilir metriklerde kırılımların toplamının genel toplama eşit olduğunu
(join'lerin satır çoğaltmadığını) kontrol ediyor. Metrik tanımları ayrıca ham
veriden bağımsız yazılmış SQL'le karşılaştırılarak doğrulandı.

### Veriden ilk bulgular

- **Geç teslim, puanı yarıya indiriyor.** Zamanında teslim edilen siparişlerin
  ortalama yorum puanı 4,29; geç teslim edilenlerin 2,27. Geç siparişlerin %62'si
  1-2 puan almış (zamanındakilerde %9).
- **Kuzeydoğu daha çok bekliyor.** Geç teslim oranı MA'da %17, CE'de %14; SP'de
  %4,5. Ortalama teslim SP'de 9 gün, MA'da 22 gün.
- **Sadakat yok denecek kadar az.** Müşterilerin %97'si tek sipariş vermiş.
- **REES46'da görüntülenen ürünün satın alınma oranı kategoriye göre 6 kat değişiyor.**
  Görüntülenen ürünün aynı oturumda satın alınma oranı elektronikte %3,9,
  giyimde %0,6.
- **Tanım seçimi sonucu ikiye katlıyor.** Ekim'in ilk haftasında oturumların %6,8'inde
  satın alma var; huni katı tanımlanırsa (aynı üründe görüntüle → sepet → satın al)
  bu oran %2,9'a düşüyor, çünkü sepet olayları eksik kaydediliyor. Projede huni
  adımları bu yüzden bağımsız bayraklarla tanımlı.

Sorgular ve diğer analizler (kohort, gaps & islands, medyan teslim süresi):
[sql/interview.sql](sql/interview.sql), açıklamalı hali [docs/interview.md](docs/interview.md).

## Testler

`dbt build` 77 veri testi çalıştırıyor. 1'i bilinçli olarak `warn`:
kaynakta kargo tarihi sipariş tarihinden önce olan 166 sipariş.
- Tüm anahtarlarda `unique` / `not_null`, bileşik grain'lerde bileşik benzersizlik.
- Fact'lerdeki anahtarlar için `relationships`.
- İş kuralları: fiyat pozitif, teslim sipariş tarihinden önce olamaz,
  `event_type` sadece view/cart/purchase, olay fiyatı negatif olamaz.
- Mutabakat: fact ile ham veri satır ve tutar olarak tutuyor; tekilleştirme
  sonrası olay sayısı ham verideki tekil satır sayısına eşit; oturum tabloları
  olay sayısını birebir taşıyor.
- SCD2: aralıklarda boşluk ya da çakışma yok; her sipariş, bağlı olduğu
  versiyonun geçerlilik aralığında.

`pytest` (257 test, LLM çağrısı yok; warehouse yoksa veriye bakan testler atlanır):
- Metrik katmanı: her metrik her izinli boyutla derlenip çalışıyor; join'ler satır çoğaltmıyor.
- Derleyici: domain kuralı, dönem kontrolü (tarih aralığı ve `year = ...` filtreleri), filtre
  çakışması, NULL boyutlu çok metrikli birleştirme, sıralama ve limit.
- Doğrulayıcı ve çalıştırıcı: yazma, dosya okuma, sistem view'ları, dev liste üreten
  fonksiyonlar, cross join, ayar değiştirme ve rol bazlı kolon kısıtını atlatma denemeleri.

## Yol haritası

- [x] 1-3. hafta: TPC-DS üzerinde dbt, star schema, SCD2, incremental (`tpcds-archive` dalı)
- [x] 4. hafta: gerçek veriye geçiş (Olist + REES46), iki alanlı model ve testler
- [x] 5. hafta: metrik katmanı (`metrics.yml`) ve dashboard (Metabase)
- [x] 6. hafta: LangGraph ajanı ve baseline text-to-SQL
- [ ] 7. hafta: değerlendirme seti (107 soru) ve karşılaştırma tablosu (set ve koşucu hazır; tam koşu sürüyor)
- [x] 8. hafta: rol bazlı kolon kısıtları, FastAPI + Streamlit
- [x] 9. hafta: CI (GitHub Actions: dbt + pytest + Docker; değerlendirme elle), Docker, Render blueprint (canlı demo için Render hesabı gerekiyor)
- [x] 10. hafta: toparlama (mimari, bulgular, "Neleri farklı yapardım", [mülakat notları](docs/interview.md)); demo linki ve GIF canlı demodan sonra

## Neleri farklı yapardım

- **Değerlendirme setini en başta yazardım.** Sorular metrik katmanından sonra yazıldı,
  hem de katalogu bilen biri tarafından. Bu GroundedSQL lehine bir yanlılık riski. Set
  ilk haftada, veriyi bilmeyen birinin sorularıyla kurulsaydı hem metrik katmanını
  yönlendirirdi hem de daha dürüst bir ölçüm olurdu.
- **Üretimde hazır bir semantik katman kullanırdım.** Join, fan-out ve dönem kontrolünü
  kendim yazmak öğretici oldu, ama dbt Semantic Layer (MetricFlow) ya da Cube bunları
  zaten çözüyor. Benim katmanımda olup onlarda olmayan kısım ajana özgü bilgi: eş
  anlamlılar, veri uyarıları, domain kuralları. Bunu hazır katmanın üstüne koyardım.
- **Değerlendirmeyi birden fazla kez koşardım.** LLM cevapları koşudan koşuya değişiyor
  (10 soruluk denemede 3. soru bir koşuda doğru, diğerinde eksikti). Tek koşu yerine 3
  koşunun ortalaması ve aralığı daha anlamlı olurdu. Ücretsiz katmanın günlük limiti
  buna izin vermedi.
- **Birbirine bağlı veri seçerdim.** Olist ve REES46 ayrı şirketler. "Sepeti terk eden
  kullanıcıların sipariş geçmişi" gibi asıl ilginç sorular bu yüzden sorulamıyor; proje
  onları reddetmeyi ölçüyor.
- **Satır bazında erişim kontrolü eklerdim.** Şu an sadece kolon kısıtı var (satıcı
  ekibi müşteri kimliğini göremez). Gerçek bir satıcı panelinde "sadece kendi
  siparişlerin" kuralı gerekir; bunun yeri derleyicinin ürettiği `where`.
- **Anlatımı da ölçerdim.** Puanlama sonuç tablosuna bakıyor; LLM'in sonucu doğru
  anlatıp anlatmadığı (doğru sayıyı yanlış yorumlamak) ölçülmüyor. Küçük bir insan
  etiketli set ya da LLM-hakem eklerdim.
- **Demoyu tam veriyle sunardım.** DuckDB tek dosya ve Render'ın ücretsiz katmanı 512 MB.
  Bu yüzden demo REES46'nın ilk 3 gününü içeriyor. MotherDuck ya da Postgres ile tam
  veri sunulabilirdi.
