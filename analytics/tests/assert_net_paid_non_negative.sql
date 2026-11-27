-- Ciro (net_paid) negatif olamaz. Dönen her satır bir hatadır.
select order_number, item_sk, net_paid
from {{ ref('fct_web_sales') }}
where net_paid < 0
