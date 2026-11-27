-- Grain: ürün versiyonu (item_sk). Satışlar doğrudan bir versiyona (item_sk) bağlı ve
-- kategori/marka o versiyondan gelir. Dikkat: bu versiyon satış tarihinde geçerli olan
-- versiyon olmayabilir. TPC-DS üreticisi satışların ~%7'sini süresi dolmuş bir versiyona
-- bağlıyor ve 5.666 item_id versiyonlar arasında kategori değiştiriyor. Biz satıştaki
-- item_sk'yi esas alıyoruz (ham veriyle birebir). Gerçek "satış anındaki kategori"
-- gerekirse item_id + [rec_start_date, rec_end_date] aralığıyla join yapılmalı.
-- item_id üzerinden "ürünün tüm versiyonları" gruplanabilir.
select
    item_sk,
    item_id,
    product_name,
    item_desc,
    coalesce(category, 'Unknown')     as category,
    category_id,
    coalesce(class, 'Unknown')        as class,
    class_id,
    coalesce(brand, 'Unknown')        as brand,
    brand_id,
    manufacturer,
    manufacturer_id,
    size,
    color,
    units,
    current_price,
    wholesale_cost,
    rec_start_date,
    rec_end_date,
    rec_end_date is null              as is_current
from {{ ref('stg_item') }}

union all

select
    -1, 'Unknown', 'Unknown', null, 'Unknown', null, 'Unknown', null, 'Unknown', null,
    null, null, null, null, null, null, null, null, null, true
