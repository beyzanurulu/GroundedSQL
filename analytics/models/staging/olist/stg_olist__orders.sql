select
    order_id,
    customer_id,
    order_status,
    order_purchase_timestamp                    as purchased_at,
    order_approved_at                           as approved_at,
    order_delivered_carrier_date                as shipped_at,      -- kargoya verildi
    order_delivered_customer_date               as delivered_at,    -- müşteriye ulaştı
    -- Saat bilgisi yok (hep 00:00). Tarih olarak tutuyoruz ki teslim zamanıyla
    -- karşılaştırırken aynı gün teslimler "geç" sayılmasın.
    cast(order_estimated_delivery_date as date) as estimated_delivery_date
from {{ source('olist', 'orders') }}
