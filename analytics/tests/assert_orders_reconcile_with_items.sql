-- fct_orders'taki sipariş toplamları kalem tablosuyla tutmalı ve hiçbir sipariş kaybolmamalı.
with items as (
    select order_id, count(*) as n, sum(price) as amount
    from {{ ref('fct_order_items') }} group by 1
)
select o.order_id, o.item_count, i.n, o.items_amount, i.amount
from {{ ref('fct_orders') }} o
full join items i using (order_id)
where o.order_id is null
   or o.item_count <> coalesce(i.n, 0)
   or o.items_amount <> coalesce(i.amount, 0)
union all
select order_id, null, null, null, null
from {{ source('olist', 'orders') }}
where order_id not in (select order_id from {{ ref('fct_orders') }})
