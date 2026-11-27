# Model tasarımı

İki ayrı alan (domain) var. Her biri kendi star schema'sı; aralarında anahtar yok.

```
raw_olist (CSV -> tablo)  ->  staging/olist (view)  ->  intermediate (view)  ->  marts/orders   (table)
raw_rees  (parquet view)  ->  staging/rees  (view)  ------------------------->  marts/behavior (table, fct_events incremental)
```

Klasör adları (`orders`, `behavior`) 5. haftada `metrics.yml`'deki `domain`
alanıyla aynı. Ajanın doğrulayıcısı iki domain'i aynı sorguda görürse duracak.

## Sipariş alanı (Olist)

```mermaid
erDiagram
    fct_orders      }o--|| dim_customer : "customer_key (SCD2 versiyonu)"
    fct_orders      }o--|| dim_date     : "order_date"
    fct_order_items }o--|| fct_orders   : "order_id"
    fct_order_items }o--|| dim_product  : "product_id"
    fct_order_items }o--|| dim_seller   : "seller_id"
    fct_order_items }o--|| dim_customer : "customer_key"
    fct_order_items }o--|| dim_date     : "order_date"

    fct_orders {
        varchar order_id PK
        varchar customer_key FK
        varchar customer_unique_id "kişi"
        varchar order_status
        date order_date
        date delivered_date "sadece delivered"
        date estimated_delivery_date
        boolean is_late
        varchar delivery_status "on_time / late / not_delivered"
        int delivery_days
        decimal items_amount "kargo hariç"
        decimal freight_amount
        decimal payment_amount
        int review_score
    }
    fct_order_items {
        varchar order_id PK
        int order_item_id PK
        varchar product_id FK
        varchar seller_id FK
        varchar customer_key FK
        varchar order_status
        date order_date
        decimal price
        decimal freight_value
    }
    dim_customer {
        varchar customer_key PK "versiyon"
        varchar customer_unique_id "kişi"
        int version_number
        varchar customer_city
        varchar customer_state
        timestamp valid_from
        timestamp valid_to
        boolean is_current
    }
    dim_product {
        varchar product_id PK
        varchar product_category "İngilizce"
        int weight_g
    }
    dim_seller {
        varchar seller_id PK
        varchar seller_city
        varchar seller_state
    }
    dim_date {
        date date PK
        int year
        int quarter
        int month
        varchar year_month
        boolean is_weekend
    }
```

| Tablo | Grain | İçerik |
|---|---|---|
| `fct_orders` | sipariş | durum, tarihler, teslim süresi, geç mi, tutarlar, ödeme, yorum puanı |
| `fct_order_items` | sipariş × ürün adedi | fiyat, kargo ücreti, satıcı; siparişin durumu, tarihi, teslim, puan ve ödeme bilgisi kopyalanmış |
| `dim_customer` | müşteri adres versiyonu (SCD2) | şehir, eyalet, posta kodu, geçerlilik aralığı |
| `dim_seller` | satıcı | şehir, eyalet |
| `dim_product` | ürün | kategori (İngilizce), boyut, ağırlık |
| `dim_date` | gün | yıl, çeyrek, ay, hafta, hafta sonu (2016-2019, iki alanın ortak takvimi) |

### Tasarım kararları

**1. İki fact: sipariş ve sipariş satırı.** Teslim, ödeme ve yorum sipariş
seviyesinde olaylar; bunları satır seviyesine koymak toplamları çoğaltırdı
(3 ürünlü siparişin yorum puanı 3 kez sayılırdı). Fiyat, ürün ve satıcı ise satır
seviyesinde. `fct_order_items` sipariş durumunu ve tarihini `fct_orders`'tan
kopyalıyor; GMV gibi sık sorulan metrikler join'siz filtrelenebiliyor.
Sipariş seviyesindeki teslim (`is_late`, `delivery_status`, `delivery_days`), puan
(`review_score`) ve ödeme (`primary_payment_type`) alanları da kopyalanıyor ki
"kategori bazında yorum puanı" ya da "satıcı bazında geç teslim" sorulabilsin.
Bu kolonlar satır seviyesinde doğrudan toplanmamalı (sipariş ürün sayısı kadar
sayılır); metrik katmanı siparişleri tekilleştiriyor (`count(distinct order_id)`,
`list(distinct {order_id, değer})`).

**2. `fct_orders` ürünü olmayan siparişleri de tutuyor.** 775 sipariş (çoğu
`unavailable`) hiç ürün satırı içermiyor. Onları atsaydık iptal oranı eksik çıkardı.

**3. SCD2 gerçek veriden.** Olist her siparişe ayrı bir `customer_id` veriyor ve
o kayıtta sipariş anındaki adresi tutuyor. `int_olist__customer_versions` kişinin
(`customer_unique_id`) siparişlerini zamana göre sıralıyor ve adres (posta kodu,
şehir, eyalet) değiştiğinde yeni versiyon açıyor. Snapshot ya da simülasyon yok.
- Fact'ler versiyona `customer_id` üzerinden bağlanıyor; bu, sipariş anındaki
  adresin ta kendisi. Tarih aralığına göre join gerekmiyor. Yine de
  `assert_order_customer_version_point_in_time` testi aynı sonucun
  `[valid_from, valid_to)` aralığından da çıktığını doğruluyor.
- İlk versiyonun `valid_from`'u 1900-01-01: müşterinin ilk siparişinden önceki
  adresini bilmiyoruz, ilk bilinen adresi geriye doğru varsayıyoruz.
- Etkisi küçük ama gerçek: Type 1 boyut kullanılsaydı 43 sipariş (6.165 R$ ürün
  tutarı) yanlış eyalete yazılırdı. Müşterilerin %97'si tek sipariş verdiği için
  büyük bir fark beklenmez; kurmamızın sebebi doğruluk ve bunun test edilebilir olması.

**4. Teslim alanları sadece teslim edilmiş siparişlerde dolu.** Durumu
`delivered` olmayan siparişte teslim tarihi varsa (6 iptal) atılıyor. `is_late`,
`delivery_days`, `days_vs_estimate` teslim edilmemişlerde NULL. Böylece
`avg(is_late)` gibi bir ifade teslim edilmemiş siparişleri sessizce "zamanında"
saymıyor. Geç teslim tarih bazında: `delivered_date > estimated_delivery_date`.

**5. Bilinmeyen üye yok.** TPC-DS'teki gibi NULL yabancı anahtar yok: her ürün
satırının ürünü ve satıcısı, her siparişin müşterisi var. Boş kategori `unknown`.

**6. Önekli kolon adları.** `customer_state` / `seller_state`, `customer_city` /
`seller_city`. Metrik derleyici iki boyutu aynı sorguya join ettiğinde çakışma olmasın.

## Davranış alanı (REES46)

```mermaid
erDiagram
    fct_events           }o--|| dim_rees_product : "product_id"
    fct_events           }o--|| fct_sessions     : "session_id"
    fct_session_products }o--|| fct_sessions     : "session_id"
    fct_session_products }o--|| dim_rees_product : "product_id"

    fct_events {
        timestamp event_at
        date event_date
        varchar event_type "view/cart/purchase"
        bigint product_id FK
        bigint user_id
        varchar session_id
        double price
    }
    fct_sessions {
        varchar session_id PK
        bigint user_id
        date session_date
        int view_count
        int cart_count
        int purchase_count
        boolean has_view
        boolean has_cart
        boolean has_purchase
        double purchase_amount
    }
    fct_session_products {
        varchar session_id PK
        bigint product_id PK
        date session_date
        boolean has_view
        boolean has_cart
        boolean has_purchase
    }
    dim_rees_product {
        bigint product_id PK
        varchar category "üst kategori"
        varchar category_code
        varchar brand
    }
```

| Tablo | Grain | İçerik | Materialization |
|---|---|---|---|
| `fct_events` | olay (tekilleştirilmiş) | tür, ürün, kullanıcı, oturum, fiyat | incremental (gün) |
| `fct_sessions` | oturum | olay sayıları, huni bayrakları, satın alma tutarı | table |
| `fct_session_products` | oturum × ürün | ürün bazında huni bayrakları | table |
| `dim_rees_product` | ürün | kategori, marka | table |

### Tasarım kararları

**7. `fct_events` incremental, güne göre.** `delete+insert`, `unique_key = event_date`.
Her çalıştırma son yüklenen günü ve sonrasını yeniden işliyor: o günün satırları
silinip yeniden ekleniyor. Böylece yarım yüklenmiş bir gün tamamlanıyor, tekrar
oluşmuyor. Olay kimliği olmadığı için satır bazında `unique_key` kurulamazdı.
Denemek için (tablo zaten doluysa ilk adımda `--full-refresh` şart; incremental
çalıştırma tarihi geriye çekince satır silmez):

```powershell
dbt build --full-refresh -s fct_events+ --vars "{rees_until: '2019-10-15'}"   # ilk 15 gün
dbt build -s fct_events+                                                       # kalan günleri ekler
```

**8. Tekilleştirme.** Kaynakta birebir aynı satırlar var. `fct_events` `select
distinct` ile tekilleştiriyor; `assert_events_deduplicated` testi fact'in satır
sayısının ham verideki tekil satır sayısına eşit olduğunu kontrol ediyor.

**9. Oturum tabloları incremental değil.** Bir oturum gece yarısını geçebiliyor;
günlük incremental bir oturum tablosu böyle oturumları ikiye bölerdi.
`fct_sessions` her seferinde `fct_events`'ten yeniden kuruluyor.

**10. `fct_session_products` neden var?** Planda kategori ve marka kırılımlı
dönüşüm metrikleri `fct_sessions` üzerinde tanımlıydı. Ama bir oturumda birçok
kategoriden ürün görülebiliyor, yani oturum grain'inde "oturumun kategorisi"
yok. Kategori hunisi oturum × ürün grain'inde tanımlı: "görüntülenen ürünlerin
yüzde kaçı aynı oturumda satın alındı". Kategorisiz huni (oturumların yüzde
kaçı satın almayla bitti) `fct_sessions`'tan.

**11. Fiyat fact'te.** Kategori ve marka ürün başına sabit, fiyat ise ay içinde
değişiyor. Bu yüzden fiyat olayın üzerinde, kategori/marka boyutta.

## Testler

| Tür | Ne kontrol ediyor |
|---|---|
| `unique` / `not_null` | tüm birincil anahtarlar |
| `unique_combination_of_columns` (kendi generic testimiz) | bileşik grain'ler |
| `relationships` | fact'lerdeki her anahtar boyutta var |
| `accepted_values` | sipariş durumu, teslim durumu, yorum puanı, `event_type` (view/cart/purchase) |
| `assert_item_price_positive` | fiyat > 0, kargo ≥ 0 |
| `assert_delivery_not_before_purchase` | teslim tarihi sipariş tarihinden önce olamaz |
| `assert_shipped_not_before_purchase` (warn) | kargo tarihi; bilinen 166 kaynak hatası |
| `assert_order_items_reconcile_with_raw` | fact = ham veri (satır ve tutar) |
| `assert_orders_reconcile_with_items` | sipariş toplamları kalemlerle tutuyor, sipariş kaybı yok |
| `assert_dim_customer_scd2_valid` | tek güncel versiyon, aralıklarda boşluk/çakışma yok |
| `assert_order_customer_version_point_in_time` | sipariş, versiyonunun geçerlilik aralığında |
| `assert_event_price_non_negative` | olay fiyatı negatif olamaz |
| `assert_events_deduplicated` | fact = ham verideki tekil olaylar |
| `assert_sessions_reconcile_with_events` | oturum tabloları olay sayısını birebir taşıyor |
