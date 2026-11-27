# Veri sözlüğü

İki gerçek veri seti var ve **birbirine bağlanmıyorlar**: ortak müşteri, ürün ya da
dönem yok. Ajan iki alanı birleştiren bir soruya "bu veriler bağlı değil" demeli.

| Alan | Veri seti | Dönem | Ham şema |
|---|---|---|---|
| `orders` | Olist Brazilian E-Commerce (Kaggle, CC BY-NC-SA 4.0) | 2016-09 .. 2018-10 | `raw_olist` |
| `behavior` | REES46 multi-category store, 2019 Ekim (Kaggle) | 2019-10-01 .. 2019-10-31 | `raw_rees` |

Rakamlar `scripts/load_raw.py` ile yüklenen tam veriye aittir ve sorguyla doğrulandı.

---

## Olist

Brezilya'daki bir pazaryeri: müşteri siparişi verir, siparişteki ürünleri farklı
satıcılar gönderebilir, kargo ve yorum süreci Olist üzerinden yürür.

### Tablolar ve grain

| Tablo | Satır | Bir satır = | Birincil anahtar |
|---|---:|---|---|
| `orders` | 99.441 | bir sipariş | `order_id` |
| `customers` | 99.441 | bir siparişin müşteri kaydı | `customer_id` |
| `order_items` | 112.650 | siparişteki **bir ürün adedi** | (`order_id`, `order_item_id`) |
| `order_payments` | 103.886 | bir ödeme | (`order_id`, `payment_sequential`) |
| `order_reviews` | 99.224 | bir yorum | (`review_id`, `order_id`) |
| `products` | 32.951 | bir ürün | `product_id` |
| `sellers` | 3.095 | bir satıcı | `seller_id` |
| `product_category_name_translation` | 71 | bir kategori çevirisi | `product_category_name` |
| `geolocation` | 1.000.163 | posta kodu öneki için bir koordinat (tekrarlı) | yok |

### İlişkiler

```
orders.customer_id          -> customers.customer_id        (1:1)
customers.customer_unique_id = kişi                          (96.096 kişi)
order_items.order_id        -> orders.order_id
order_items.product_id      -> products.product_id
order_items.seller_id       -> sellers.seller_id
order_payments.order_id     -> orders.order_id
order_reviews.order_id      -> orders.order_id
products.product_category_name -> product_category_name_translation
```

Yetim kayıt yok: her ürün satırının ürünü ve satıcısı var.

### Tuzaklar

1. **`customer_id` kişi değil, sipariş.** Her siparişe yeni bir `customer_id`
   verilmiş (99.441 sipariş, 99.441 `customer_id`). Kişiyi `customer_unique_id`
   tanımlıyor (96.096 kişi). "Müşteri sayısı" `customer_id` ile sayılırsa
   tekrar eden müşteriler ayrı kişi sayılır.
   - Müşterilerin %97'si tek sipariş vermiş (93.099 kişi). Tekrar eden 2.997 kişi var.
2. **Adres sipariş anındaki adres; bu yüzden SCD2 gerçek.** Aynı kişinin farklı
   siparişleri farklı adreslerden gelebiliyor: 252 kişide toplam 259 adres
   değişikliği var, bunların 40'ı eyalet değişikliği (39 kişi). 3 kişi eski adresine
   dönmüş (A → B → A). Versiyon (posta kodu öneki, şehir, eyalet) üçlüsüyle
   tanımlı; 259 değişikliğin 3'ü aynı posta kodu ve eyalette sadece şehir adının
   değişmesi (ör. guara ↔ brasilia, 71065 DF). Posta kodu öneki 5 hane ve kaba
   olduğu için bunları da değişiklik sayıyoruz. Aynı anda (aynı saniyede) farklı adreslerden verilmiş sipariş yok,
   yani versiyon sırası belirsiz değil.
3. **Teslim tarihi her zaman güvenilir değil.**
   - 8 siparişin durumu `delivered` ama teslim tarihi boş.
   - 6 iptal siparişin teslim tarihi dolu.
   - `shipped`, `invoiced`, `processing` gibi durumlarda teslim tarihi doğal olarak boş.
   - Karar: `fct_orders.delivered_at` sadece `order_status = 'delivered'` olanlarda
     tutuluyor. Teslim metrikleri (`is_late`, `delivery_days`) teslim edilmemiş
     siparişlerde NULL; oranlar bu siparişler hariç tutularak hesaplanmalı.
     Teslim edilmiş ve tarihi olan 96.470 sipariş var.
4. **Tahmini teslim tarihinde saat yok.** `order_estimated_delivery_date` hep 00:00.
   Teslim zamanı (saatli) bununla doğrudan karşılaştırılırsa tahmini günde teslim
   edilenler de "geç" sayılır: 7.826 geç (teslim edilmiş siparişlerde). Doğrusu tarih bazında karşılaştırmak:
   6.534 geç (teslim edilenlerin %6,77'si).
5. **Kargo tarihi sipariş tarihinden önce olabiliyor.** 166 siparişte
   `order_delivered_carrier_date < order_purchase_timestamp` (kaynak hatası).
   Teslim metriklerinde kargo tarihini kullanmıyoruz; bir `warn` testi sayıyı izliyor.
6. **Ürün satırı olmayan siparişler.** 775 siparişin hiç ürünü yok (603 `unavailable`,
   164 `canceled`, ...). `fct_orders`'ta tutuluyorlar ki iptal oranının paydası doğru
   olsun; `fct_order_items`'ta doğal olarak yoklar.
7. **`order_items` bir satır = bir adet.** Aynı üründen 3 tane alınırsa
   `order_item_id` 1, 2, 3 olur. Adet kolonu yok, adet = satır sayısı. Siparişte
   ortalama 1,14 satır, en fazla 21.
8. **Bir siparişte birden fazla satıcı olabilir** (1.278 sipariş). Teslim tarihi
   sipariş seviyesinde. "Satıcı bazında geç teslim" sorusu bu siparişleri her
   satıcıya ayrı ayrı yazar; metrik katmanında bilinçli bir karar olarak not edilmeli.
9. **Ödeme ≠ ürün + kargo.** Ürünü olan 576 siparişte ödenen toplam, ürün + kargo
   toplamından farklı. 273'ünde fark tam 1 kuruş (taksit yuvarlaması); kalan 303
   siparişte fark ortalama +9,5 R$, 277'si kredi kartı (taksit farkı). Ayrıca ürün
   satırı olmayan 772 siparişin ödeme kaydı var.
   GMV için `order_items.price`, tahsilat için `payment_value` kullanılmalı.
   1 siparişin ödeme kaydı yok.
10. **Yorumlar tekil değil.** 789 `review_id` birden fazla siparişte geçiyor ve 547
    siparişin birden fazla yorumu var. 768 siparişin hiç yorumu yok. Siparişin
    puanı olarak en son cevaplanan yorumu alıyoruz.
11. **Kategori adları Portekizce, çeviri eksik.** 610 ürünün kategorisi boş
    (`unknown`). Çeviri tablosunda 2 kategori yok (`pc_gamer`,
    `portateis_cozinha_e_preparadores_de_alimentos`, toplam 13 ürün); bunları
    `seeds/category_translation_missing.csv` ile tamamladık.
12. **Dönemin uçları kesik.** 2016-09: 4, 2016-10: 324, 2016-11: 0, 2016-12: 1
    sipariş (2016'da tek dolu ay Ekim); 2018-09 ve
    2018-10: toplam 20 sipariş (çoğu iptal). Gerçek veri 2017-01 .. 2018-08 arası.
    "2018 Eylül cirosu" ya da "2016'ya göre büyüme" gibi sorular yanıltıcı sonuç verir.
13. **Ücretsiz kargo var.** 383 ürün satırında `freight_value = 0`. Fiyat hep pozitif
    (en düşük 0,85 R$).
14. **Kolon adında yazım hatası:** `product_name_lenght`, `product_description_lenght`.
    Staging'de düzeltildi.

---

## REES46

Çok kategorili bir online mağazanın (elektronik ağırlıklı) tıklama akışı. Her satır
bir kullanıcı olayı: ürün görüntüleme, sepete ekleme ya da satın alma.

### Tablo ve grain

| Tablo | Satır | Bir satır = | Birincil anahtar |
|---|---:|---|---|
| `events` | 42.448.764 | bir olay | yok (birebir tekrarlar var) |

Kolonlar: `event_time` (UTC), `event_type` (view / cart / purchase), `product_id`,
`category_id`, `category_code`, `brand`, `price`, `user_id`, `user_session`.

### Tuzaklar

Ayda 3,02 milyon kullanıcı, 9,24 milyon oturum, 166.794 ürün. Olayların %96'sı
görüntüleme (40,8 M), %2,2'si sepete ekleme (0,93 M), %1,7'si satın alma (0,74 M).
Günlük 1,13-1,64 milyon olay.

1. **Olay kimliği yok, birebir tekrarlar var.** 30.220 satır, bütün kolonlarıyla
   başka bir satırın aynısı. Bunların 28.073'ü sepete ekleme: büyük ihtimalle aynı
   saniyede çift tıklama. Aynı saniyede gerçekten iki adet eklenmiş olsa da bunu
   ayırt edecek bir kolon yok; tekilleştiriyoruz. `fct_events` 42.418.544 satır.
   Sepet sayılarına etkisi ~%3.
2. **Kategori ve marka çoğu zaman boş.** Olayların %31,8'inde `category_code`,
   %14,4'ünde `brand` boş. Ürün bazında: 166.794 ürünün 93.644'ünde kategori,
   43.593'ünde marka yok. İkisi de `unknown` olarak gösteriliyor. "Kategori
   bazında dönüşüm" sorularında `unknown` görüntülemelerin üçte birine yakın;
   sonucu yorumlarken bunu söylemek gerekiyor.
   - `category_id` her zaman dolu ama numerik; anlamlı isim sadece `category_code`'da.
3. **Kategori ürün başına sabit, marka neredeyse sabit.** Her ürünün tek bir
   `category_id` / `category_code` değeri var. 137 ürünün markası ay içinde
   değişiyor; en son görüleni alıyoruz. Fiyat ise 57.550 üründe değişiyor, bu
   yüzden olayın üzerinde.
4. **Satın almaların yarısından fazlası sepetsiz.** Satın alma içeren 629.560
   oturumun 337.699'unda (%54) sepete ekleme olayı yok ("hemen al" akışı ya da
   eksik kayıt). Bu yüzden huni view → cart → purchase diye katı sırayla
   tanımlanırsa satın almaların yarısı kaybolur. Metrikler her adımı bağımsız
   bayrakla tanımlıyor (`has_cart`, `has_purchase`).
   - Sepet terk oranı = sepete ekleme olan oturumlardan satın almasız bitenlerin
     payı: %49,07.
5. **Oturum kimliği iki olayda boş.** `fct_events`'te duruyorlar, oturum
   tablolarına alınmıyorlar.
6. **Oturumlar günü aşabiliyor, bazıları birden fazla kullanıcıya ait.** 29.606
   oturum gece yarısını geçiyor; oturumun tarihi ilk olayın günü. 348 oturumda
   birden fazla `user_id` var; oturumun kullanıcısı ilk olaydaki kullanıcı.
7. **Fiyat 0 olan olaylar.** 68.670 olayda fiyat 0 (68.521 görüntüleme, 149 sepet,
   hiç satın alma yok). Negatif fiyat yok.
8. **Zaman UTC.** `event_time` "2019-10-01 00:00:04 UTC" biçiminde metin; yüklerken
   timestamp'e çeviriyoruz, saat dilimi dönüşümü yapmıyoruz. Gün sınırları UTC'ye göre.
9. **Sepet olayları bazı günlerde eksik kaydedilmiş görünüyor.** Günlük satın
   alma sayısı ay boyunca 19-31 bin arasında dengeli. Sepete ekleme / satın alma
   oranı ise iki ayrı seviyede: 4-6 ve 14-27 Ekim'de (17 gün) 1,4-1,8; kalan 14
   günde 0,78-0,97. Yani bu 14 günde satın almadan daha az sepete ekleme var.
   Gerçek kullanıcı davranışı bu kadar keskin ve günü gününe değişmez; büyük
   ihtimalle sepet olayının izlenmesi (tracking) o günlerde farklı çalışıyor.
   - Sonuç: sepet içeren metrikler (sepet terk oranı, sepete ekleme oranı) günler
     arasında karşılaştırılabilir değil; aylık değer iki farklı ölçümün karışımı.
     Satın alma ve görüntüleme metrikleri bundan etkilenmiyor.
   - Ajan sepet metriklerinde bu uyarıyı vermeli; metrik tanımına not olarak eklenecek.
10. **Dönem tek ay.** Sadece 2019 Ekim. "Geçen aya göre büyüme" ya da "Kasım"
   soruları cevaplanamaz; ajan bunu söylemeli.

### Davranış metrikleri için temel değerler

| | Değer |
|---|---:|
| Oturum | 9.244.421 |
| Sepete ekleme olan oturum | %6,20 |
| Satın alma olan oturum | %6,81 |
| Görüntüleme olan oturumların satın almayla bitme oranı | %6,80 |
| Sepet terk oranı (tuzak 9'a bak) | %49,07 |
| Görüntülenen ürünün aynı oturumda satın alınma oranı | %2,48 |
| Satın alma tutarı (ay toplamı) | 229,9 milyon |

Kategori bazında görüntülenen ürünün satın alınma oranı en yüksek `electronics`'te
(%3,88), en düşük `apparel`'da (%0,60).
