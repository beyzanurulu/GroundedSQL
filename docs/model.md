# Model tasarımı

Kimball tarzı bir star schema kullanıyoruz. Ortada iki fact tablo var, etraflarında
ortak boyutlar (conformed dimensions) duruyor. dbt'de üç katman var:

```
raw (TPC-DS)  ->  staging (stg_*, view)  ->  intermediate (int_*, view)  ->  marts (fct_*/dim_*, table)
                                    \-> snapshots (customer_snapshot, SCD2)
```

## Şema

```mermaid
erDiagram
    fct_web_sales }o--|| dim_date      : "sold_date_sk"
    fct_web_sales }o--|| dim_item      : "item_sk"
    fct_web_sales }o--|| dim_customer  : "customer_key (SCD2 versiyonu)"
    fct_web_sales }o--|| dim_promotion : "promo_sk"
    fct_web_sales }o--|| dim_web_site  : "web_site_sk"

    fct_web_returns }o--|| dim_date      : "sold_date_sk / returned_date_sk"
    fct_web_returns }o--|| dim_item      : "item_sk"
    fct_web_returns }o--|| dim_customer  : "customer_key"
    fct_web_returns }o--|| dim_promotion : "promo_sk"
    fct_web_returns }o--|| dim_web_site  : "web_site_sk"
    fct_web_returns |o--|| fct_web_sales : "order_number + item_sk"

    fct_web_sales {
        bigint order_number PK
        bigint item_sk PK
        bigint sold_date_sk FK
        date sold_date
        bigint customer_sk "kalıcı müşteri"
        varchar customer_key FK
        bigint promo_sk FK
        bigint web_site_sk FK
        boolean is_first_order
        bigint quantity
        decimal sales_amount "brüt, kupon öncesi"
        decimal coupon_amount
        decimal net_paid "net ciro"
        decimal net_profit
    }
    fct_web_returns {
        bigint order_number PK
        bigint item_sk PK
        bigint returned_date_sk FK
        bigint sold_date_sk FK
        varchar customer_key FK
        bigint promo_sk FK
        bigint web_site_sk FK
        bigint return_quantity
        decimal return_amount "kupon öncesi"
        decimal net_loss
    }
    dim_customer {
        varchar customer_key PK "versiyon"
        bigint customer_sk "kalıcı"
        varchar first_name "PII"
        varchar email "PII"
        varchar state
        timestamp valid_from
        timestamp valid_to
        boolean is_current
    }
    dim_item {
        bigint item_sk PK
        varchar item_id
        varchar category
        varchar class
        varchar brand
    }
    dim_date {
        bigint date_sk PK
        date date
        int year
        int quarter
        int month
        varchar year_month
        boolean is_weekend
    }
    dim_promotion {
        bigint promo_sk PK
        varchar promo_name
        varchar channel
    }
    dim_web_site {
        bigint web_site_sk PK
        varchar site_name
        varchar site_state
    }
```

## Tablolar

| Tablo | Grain | İçerik | Materialization |
|---|---|---|---|
| `fct_web_sales` | sipariş × ürün | adet, brüt satış, indirim, kupon, net ciro, kâr, ilk sipariş mi | incremental |
| `fct_web_returns` | iade × ürün | iade adedi, iade tutarı, net zarar | table |
| `dim_customer` | müşteri **versiyonu** (SCD2) | ad, e-posta, adres, eyalet, geçerlilik aralığı | table (snapshot'tan) |
| `dim_item` | ürün versiyonu | kategori, sınıf, marka | table |
| `dim_date` | gün | yıl, çeyrek, ay, hafta sonu mu, tatil mi | table |
| `dim_promotion` | kampanya | kanal, amaç | table |
| `dim_web_site` | site versiyonu | site adı. Konum kolonları `site_` önekli, `dim_customer.state` ile çakışmasın diye | table |

Ara katmanda iki model var:
- `int_web_sales`: satış satırlarında NULL kalan sipariş seviyesindeki tarih ve
  müşteriyi aynı siparişin diğer satırlarından dolduruyor ve `is_first_order`'ı
  hesaplıyor.
- `int_web_returns_with_sales`: iadeyi satışına bağlıyor.

## Tasarım kararları

### 1. `fct_web_sales` grain'i: sipariş × ürün
Ham verideki en ince seviye bu. Bu seviyede hem satır bazlı metrikler (ciro, adet)
hem de sipariş bazlı metrikler (`count(distinct order_number)`, ortalama sepet)
hesaplanabiliyor. Sipariş seviyesinde ayrı bir fact tabloya şu an ihtiyaç yok,
çünkü her siparişin tek müşterisi ve tek tarihi var. Bunu garanti etmek için ham
veride satır bazında NULL kalan tarih ve müşteri, `int_web_sales`'te siparişin
diğer satırlarından dolduruluyor. Bunu `assert_one_date_and_customer_per_order`
testi kontrol ediyor. Sepet analizi önemli hale gelirse `fct_web_orders` eklenebilir.

### 2. İadeler ayrı bir fact
İade ayrı bir iş olayı. Kendi tarihi var, satıştan aylarca sonra gerçekleşebiliyor
(medyan 182 gün). Bu yüzden iadeyi satış tablosuna kolon olarak eklemek iki
soruna yol açardı:
- `fct_web_sales` incremental olduğu için geç gelen iadeler eski satırlara hiç yazılmazdı.
- "İade tarihine göre" analiz yapılamazdı.

Bunun yerine `fct_web_returns` boyut anahtarlarını (ürün, müşteri, kampanya,
**satış tarihi**) satıştan devralıyor. Böylece "kategori bazında iade oranı"
hesaplanırken pay ve payda aynı kırılımda oluyor.

### 3. `dim_customer` neden SCD Type 2?
Ham `customer` tablosu sadece güncel adresi tutuyor. Bir müşteri 2001'de Michigan'dan
Indiana'ya taşınırsa, Type 1 bir boyutta 1998–2001 arasındaki Michigan siparişleri
de geriye dönük olarak Indiana'ya yazılır. Bu da eyalet bazında geçmiş ciroyu
değiştirir: geçen yılın raporu bugün tekrar çalıştırılınca farklı sonuç verir.

SCD2'de her taşınma yeni bir satır açıyor. Fact tablo, satış anında geçerli olan
versiyona (`customer_key`) bağlanıyor. Böylece:
- Eski siparişler eski eyalette kalıyor.
- `customer_sk` ile müşterinin bütün geçmişi tek kişi olarak sayılabiliyor
  (aktif müşteri, müşteri başına ciro).

Uygulama ayrıntıları:
- **Snapshot stratejisi `timestamp`.** `check` stratejisi `valid_from` olarak dbt'nin
  çalıştığı anı (2026) yazardı. O zaman 1998–2003 satışları hiçbir değişikliği
  "görmezdi". Bunun yerine `simulate_changes.py` taşınma tarihini
  `raw.customer_updates` tablosuna yazıyor, `stg_customer.updated_at` de bu
  tarihten türetiliyor. Böylece taşınma geçmiş bir tarihte (ör. 2001-07-01)
  gerçekleşmiş gibi modellenebiliyor.
- İlk versiyonun `valid_from`'u 1900-01-01'e çekiliyor. Böylece müşteri hiçbir
  versiyona düşmeden satış yapmış olamıyor.
- Aralıklar yarı açık: `[valid_from, valid_to)`. Taşınma günündeki satış yeni
  versiyona düşüyor. Güncel versiyonun `valid_to` değeri 9999-12-31.
- Bilinen bir sınırlama var: geçmiş tarihli bir değişiklik geldiğinde incremental
  `fct_web_sales` içindeki eski satırların `customer_key`'i eskiyor. Bu durumda
  `dbt build --full-refresh -s dim_customer+` çalıştırmak gerekiyor. Bu komut
  `dim_customer`'ı ve ona bağlı iki fact'i birlikte yeniden kuruyor. Unutulursa
  `assert_fact_customer_version_point_in_time` testi hata veriyor. Gerçek bir
  sistemde değişiklikler "bugün" tarihli geleceği için bu sorun olmaz.

### 4. Bilinmeyen üye (-1)
TPC-DS yabancı anahtarlarda kasıtlı NULL bırakıyor. Inner join bu satırları sessizce
düşürür, ciro da eksik çıkar. Her boyuta `-1 / 'Unknown'` satırı ekledik ve
fact'teki NULL anahtarları -1 yaptık. Sonuç olarak:
- Fact ile ham veri satır ve tutar olarak birebir tutuyor
  (`tests/assert_sales_reconcile_with_raw.sql`).
- `relationships` testleri NULL istisnası olmadan geçiyor.
- Metrik katmanı boyutlara güvenle inner join yapabiliyor.

### 5. Ciro tanımı: `net_paid`
"Ciro" = `net_paid` = brüt satış − kupon. Vergi ve kargo hariç. Bu tercih metrik
katmanında (`metrics.yml`) tek bir yerde tanımlanacak. Ajanın her soruda aynı
tanımı kullanması projenin ana fikri.

İade tutarı kupon öncesi olduğu için iade oranı tanımında dikkat gerekiyor.
`iade / net ciro` oranı yaklaşık %11 şişik çıkıyor
([data_dictionary.md](data_dictionary.md), tuzak 1).

### 6. `fct_web_sales` neden incremental?
Satışlar sadece ekleniyor (append-only) ve tarih sırasıyla geliyor. Her
çalıştırmada sadece en son `sold_date_sk`'den sonraki satırlar işleniyor.
`unique_key = [order_number, item_sk]` sayesinde aynı satır iki kez gelirse
çoğalmıyor, güncelleniyor (delete+insert). `fct_web_returns` ise tam tablo, çünkü
iadeler eski satışlara geç geliyor.

## Testler

| Tür | Ne kontrol ediyor |
|---|---|
| `unique` / `not_null` | tüm birincil anahtarlar |
| `unique_combination_of_columns` (kendi generic testimiz) | fact grain'i: (order_number, item_sk) |
| `relationships` | fact'lerdeki her anahtar boyutta var |
| `accepted_values` | kategori ve kampanya kanalı değerleri |
| `assert_net_paid_non_negative` | ciro negatif olamaz |
| `assert_return_not_exceeding_sale` | iade adedi/tutarı satışını aşamaz |
| `assert_no_returns_dropped` | iade join'i satır kaybettirmiyor |
| `assert_sales_reconcile_with_raw` | fact = ham veri (satır sayısı ve ciro) |
| `assert_dim_customer_scd2_valid` | her müşteride tek güncel versiyon, aralıklarda boşluk/çakışma yok |
| `assert_dim_customer_matches_snapshot` | snapshot'taki her versiyon dim_customer'a ulaşmış |
| `assert_fact_customer_version_point_in_time` | fact'lerdeki customer_key satış tarihinde geçerli versiyon, iade ile satışı aynı versiyonda |
| `assert_one_date_and_customer_per_order` | her siparişin tek tarihi ve tek müşterisi var (sipariş sayıları kırılımlarda doğru toplanır) |
