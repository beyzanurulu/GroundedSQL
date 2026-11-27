-- Her siparişin fact'te tek bir satış tarihi ve tek bir müşterisi olmalı.
-- Aksi halde "tarih/eyalet bazında sipariş sayısı" toplamı toplam sipariş sayısını aşar
-- (bkz. int_web_sales: satır bazındaki NULL'lar sipariş bazında dolduruluyor).
select
    order_number,
    count(distinct sold_date_sk) as n_dates,
    count(distinct customer_key) as n_customer_versions
from {{ ref('fct_web_sales') }}
group by order_number
having count(distinct sold_date_sk) > 1
    or count(distinct customer_key) > 1
