-- Her satır bir adet. Aynı üründen 3 tane alınırsa order_item_id 1, 2, 3 olur.
select
    order_id,
    order_item_id,
    product_id,
    seller_id,
    shipping_limit_date              as shipping_limit_at,
    cast(price as decimal(12, 2))         as price,
    cast(freight_value as decimal(12, 2)) as freight_value
from {{ source('olist', 'order_items') }}
