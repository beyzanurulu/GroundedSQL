-- Bir satır = siparişteki bir ürün adedi (order_id, order_item_id).
-- Aynı üründen 2 tane alınırsa 2 satır olur; adet = count(*).
-- Sipariş seviyesindeki alanlar (durum, tarih, müşteri, teslim, yorum, ödeme)
-- fct_orders'tan kopyalanır. Böylece GMV gibi metrikler join'siz filtrelenebiliyor
-- ve sipariş seviyesindeki metrikler (geç teslim, puan, teslim süresi) satıcı ya da
-- kategori kırılımında sipariş bazında sayılabiliyor: metrik katmanı siparişleri
-- tekilleştirir (count(distinct order_id), list(distinct {order_id, değer})).
-- Bu kolonları satır seviyesinde doğrudan toplamak siparişi ürün sayısı kadar sayar.
select
    i.order_id,
    i.order_item_id,
    i.product_id,
    i.seller_id,
    o.customer_key,
    o.customer_unique_id,
    o.order_status,
    o.order_date,
    o.is_delivered,
    o.is_late,
    o.delivery_status,
    o.delivery_days,
    o.review_score,
    o.has_review,
    o.primary_payment_type,
    o.purchased_at,
    i.shipping_limit_at,
    i.price,
    i.freight_value
from {{ ref('stg_olist__order_items') }} i
join {{ ref('fct_orders') }} o using (order_id)
