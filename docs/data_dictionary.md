# Veri sözlüğü: ham TPC-DS web kanalı

Bu dosya 1. haftanın çıktısı: hangi tablonun neyi temsil ettiği (grain), tabloların
nasıl bağlandığı ve veride karşılaşılan tuzaklar. Rakamlar `sf=1` içindir ve
`scripts/generate_data.py 1` ile üretilmiştir.

## Tablolar ve grain

| Tablo | Satır (sf=1) | Grain: bir satır = | Birincil anahtar |
|---|---:|---|---|
| `web_sales` | 719.384 | bir siparişteki bir ürün (sipariş satırı) | (`ws_order_number`, `ws_item_sk`) |
| `web_returns` | 71.763 | bir iade edilen sipariş satırı | (`wr_order_number`, `wr_item_sk`) |
| `customer` | 100.000 | bir müşteri (sadece güncel hali) | `c_customer_sk` |
| `customer_address` | 50.000 | bir adres | `ca_address_sk` |
| `item` | 18.000 | bir ürünün bir **versiyonu** | `i_item_sk` |
| `date_dim` | 73.049 | bir gün (1900–2100) | `d_date_sk` |
| `promotion` | 300 | bir kampanya | `p_promo_sk` |
| `web_site` | 30 | bir web sitesinin bir **versiyonu** | `web_site_sk` |

Bunların hepsi sorguyla doğrulandı. Örneğin (`ws_order_number`, `ws_item_sk`)
ikilisinde hiç tekrar yok.

Siparişler hakkında:
- 60.000 sipariş var ve sipariş başına ortalama 12 satır düşüyor (en az 8, en fazla 16).
- NULL olmayan değerlere bakınca her siparişin tek bir müşterisi ve tek bir satış
  tarihi var. Ama bazı satırlarda bu değerler NULL: 188 siparişin en az bir
  satırında tarih, 167 siparişin en az bir satırında müşteri boş. Bu satırlar
  doğrudan "bilinmiyor" (-1) yapılırsa sipariş ikiye bölünür ve yıl bazında
  sipariş sayılarının toplamı 60.000 yerine 60.188 çıkar. Bu yüzden
  `int_web_sales` bu değerleri aynı siparişin diğer satırlarından dolduruyor.
  Kampanya (`ws_promo_sk`) ve site (`ws_web_site_sk`) ise satır seviyesinde,
  yani aynı siparişte farklı olabiliyor.

## İlişkiler

```
web_sales.ws_sold_date_sk      -> date_dim.d_date_sk
web_sales.ws_item_sk           -> item.i_item_sk
web_sales.ws_bill_customer_sk  -> customer.c_customer_sk
web_sales.ws_bill_addr_sk      -> customer_address.ca_address_sk
web_sales.ws_promo_sk          -> promotion.p_promo_sk
web_sales.ws_web_site_sk       -> web_site.web_site_sk

web_returns.(wr_order_number, wr_item_sk) -> web_sales.(ws_order_number, ws_item_sk)
web_returns.wr_returned_date_sk           -> date_dim.d_date_sk
web_returns.wr_returning_customer_sk      -> customer.c_customer_sk

customer.c_current_addr_sk     -> customer_address.ca_address_sk
```

Her iadenin eşleşen bir satışı var, yani sahipsiz iade yok.

## Tutar kolonları

Bir satış satırı için tutarlar şöyle bağlanıyor:

```
ws_ext_list_price   = adet × liste fiyatı
- ws_ext_discount_amt                       (ürün indirimi)
= ws_ext_sales_price  = adet × satış fiyatı   -> "brüt satış"  (sales_amount)
- ws_coupon_amt                             (kupon)
= ws_net_paid                               -> "net ciro"    (net_paid)
+ ws_ext_tax, ws_ext_ship_cost              -> net_paid_inc_tax / _inc_ship / _inc_ship_tax
ws_net_profit = ws_net_paid - ws_ext_wholesale_cost
```

İadede `wr_return_amt` = `wr_return_quantity × ws_sales_price`. Üç değerin de
bilindiği 66.974 iadenin hiçbirinde bu kural bozulmuyor. Kalan 4.789 iadede
değerlerden en az biri NULL.

## Tuzaklar

Metrik ve test yazarken bunları bilmek gerekiyor.

1. **İade tutarı kupon öncesi.** `wr_return_amt`, satışın `ws_net_paid` değerini
   7.184 satırda aşıyor. Bunların 7.181'i kuponlu satış (3'ünde kupon NULL), yani
   veri hatası değil. `ws_ext_sales_price` değerini ise hiçbir satırda aşmıyor.
   - Test: "iade ≤ brüt satış" (`sales_amount`), "iade ≤ net_paid" değil.
   - Metrik: iade tutarı net ciroya bölünürse oran %5,55 çıkıyor, brüt satışa
     bölünürse %4,99. Yani `iade / net ciro` oranı yaklaşık %11 şişik. Bu sapma
     kategoriler arasında hemen hemen aynı, bu yüzden sıralamayı bozmuyor ama
     oranın kendisi yanıltıcı. 4. haftada iade oranı tanımlanırken pay ve payda
     aynı tabanda olmalı.
2. **Yabancı anahtarlarda ve tutarlarda kasıtlı NULL var.** `web_sales`'te her
   kolonun yaklaşık %0,03'ü boş: `ws_sold_date_sk` 189, `ws_bill_customer_sk` 167,
   `ws_promo_sk` 184, `ws_web_site_sk` 186, `ws_net_paid` 169 satırda. `web_returns`'te
   bu oran çok daha yüksek, yaklaşık %4,4: `wr_returned_date_sk` 3.127,
   `wr_returning_customer_sk` 3.138, `wr_return_quantity` 3.147, `wr_return_amt`
   3.211 satırda boş.
   - NULL anahtarlı satırlar inner join'de sessizce kaybolur. Marts katmanında
     "bilinmeyen üye" (-1) kullandık. Sipariş seviyesindeki tarih ve müşteri ise
     önce aynı siparişin diğer satırlarından dolduruluyor (yukarıya bak).
   - Boş iade tutarları `sum()`'da düşer ve iade toplamını yaklaşık %2,4 eksik
     gösterir. Adet ve fiyatın bilindiği 1.636 iadede tutarı yukarıdaki kuralla
     dolduruyoruz (`is_return_amount_imputed`). 1.575 iadede tutar hâlâ bilinmiyor.
3. **`item` ve `web_site` zaten SCD2.** 9.000 farklı `i_item_id` için 18.000 satır,
   15 site için 30 satır var. Satışlar doğrudan versiyon anahtarına (`i_item_sk`)
   bağlı. Ürün bazında saymak için `i_item_id` kullanılmalı.
   - 50.333 satış (%7), satış tarihinde süresi dolmuş bir ürün versiyonuna bağlı.
     Bu, TPC-DS'in rastgele üretiminden kaynaklanıyor. 5.666 ürün de versiyonlar
     arasında kategori değiştiriyor. Biz kategoriyi satışın kaydettiği versiyondan
     alıyoruz. Bu, ham veriyle birebir tutuyor ama her zaman "satış anındaki
     kategori" anlamına gelmiyor.
4. **`customer` sadece güncel adresi tutuyor.** Müşteri taşınırsa geçmiş
   siparişleri de yeni eyalete yazılır. `dim_customer`'ın SCD2 olmasının sebebi bu.
   - `ws_bill_addr_sk` neredeyse hiçbir satırda müşterinin güncel adresine eşit
     değil (719.126 satır farklı). TPC-DS'te fatura adresi bağımsız ve rastgele.
     Biz eyalet kırılımında müşterinin adresini (SCD2) kullanıyoruz.
5. **İadeyi yapan müşteri çoğu zaman satın alan müşteri değil.** İadelerin 68.219'unda
   (%95) `wr_returning_customer_sk` satışın müşterisinden farklı. Bu da rastgele
   üretimden kaynaklanıyor. `fct_web_returns` müşteriyi satıştan alıyor.
6. **Tarih aralığı.** Satışlar 1998-01-02 ile 2003-01-02 arasında. Yani 2003 sadece
   2 gün (1.539 satır). İadeler 2003-12-21'e kadar uzanıyor. Satıştan iadeye
   medyan süre 182 gün, en uzun süre 360 gün.
   - "2003 cirosu" sorusu anlamsız derecede küçük bir sonuç döner. "Son tam yıl" 2002'dir.
   - Her yılın Ağustos–Aralık dönemi ilk 7 ayın yaklaşık 2–3,5 katı.
7. **Kâr negatif.** Satırların yaklaşık %61'inde `ws_net_profit < 0`, yani toplam
   kâr her kategoride eksi. Bu sentetik veri; "kâr" metriği negatif çıkabilir ve
   ajan bunu hata sanmamalı.
8. **Promosyon verisi zayıf.** Kampanyalarda sadece `p_channel_dmail` 'Y' değeri
   alıyor (158/300). Diğer kanalların hepsi 'N' ya da NULL. `p_purpose` neredeyse
   hep 'Unknown', `p_discount_active` hep 'N'. Bunun yanında satışların neredeyse
   hepsinde bir `ws_promo_sk` var.
   - "Kampanyalı satış payı" metriğini `promo_sk IS NOT NULL` ile tanımlamak
     yaklaşık %100 verir, yani anlamsız. Daha anlamlı adaylar şunlar: kuponlu satış
     payı (`coupon_amount > 0`, satırların %19,6'sı) ya da `channel = 'direct_mail'`
     olan kampanyaların payı.
9. **Kategori NULL olabilir.** 43 ürünün kategorisi yok. `dim_item`'da bunları 'Unknown'
   olarak gösteriyoruz.
10. **Eksik eyalet.** 1.550 adresin eyaleti NULL. Eyalet kırılımında 'Unknown' bir
    eyalet gibi listeleniyor.
11. **Müşterilerin yarısı web'den hiç alışveriş yapmamış.** 100.000 müşterinin 54.839'u
    `web_sales`'te yok (diğer kanalları kullanıyorlar). "Aktif müşteri" metriği bu
    yüzden satış tablosundan sayılmalı, `customer`'dan değil.
12. **`c_first_sales_date_sk` web'deki ilk alışverişi göstermiyor.** Bu kolon, 45.161
    web müşterisinin sadece 8'inde web'deki ilk satış tarihine eşit. 11.469 müşteride
    ilk web alışverişinden sonraki bir tarih, 1.569 müşteride NULL. "Yeni müşteri"
    için kullanılmamalı. Bunun yerine `fct_web_sales.is_first_order` var.
    - Veri 1998'de başladığı için 1998'in "yeni" müşterileri şişik görünüyor: yıllara
      göre ilk web siparişi 1998'de 11.309, 1999'da 10.003, 2000'de 8.759, 2001'de
      8.100, 2002'de 6.909. 1998'den önce alışveriş yapmış biri de 1998'de "yeni"
      sayılıyor (sol sansür).

## Keşif sorguları

10 sorgu [sql/exploration.sql](../sql/exploration.sql) içinde. Hepsini şöyle çalıştırabilirsin:
`python scripts/run_sql.py sql/exploration.sql`
