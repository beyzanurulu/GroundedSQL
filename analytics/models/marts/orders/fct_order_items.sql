-- Bir satır = siparişteki bir ürün adedi (order_id, order_item_id).
-- Aynı üründen 2 tane alınırsa 2 satır olur; adet = count(*).
-- Sipariş seviyesindeki alanlar (durum, tarih, müşteri) fct_orders'tan kopyalanır
-- ki GMV gibi metrikler tek tabloyla, join'siz filtrelenebilsin.
select
    i.order_id,
    i.order_item_id,
    i.product_id,
    i.seller_id,
    o.customer_key,
    o.customer_unique_id,
    o.order_status,
    o.order_date,
    o.purchased_at,
    i.shipping_limit_at,
    i.price,
    i.freight_value
from {{ ref('stg_olist__order_items') }} i
join {{ ref('fct_orders') }} o using (order_id)
