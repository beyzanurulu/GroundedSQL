-- İade, satışından büyük olamaz: ne adet olarak ne tutar olarak.
--
-- Dikkat: tutarı net_paid ile DEĞİL sales_amount ile karşılaştırıyoruz. return_amount
-- kupon öncesi hesaplanıyor (iade_adedi × birim satış fiyatı). Kuponlu satışlarda
-- return_amount > net_paid olabiliyor (sf=1'de ~7 bin satır) ve bu bir veri hatası değil.
select
    r.order_number,
    r.item_sk,
    r.return_quantity,
    s.quantity,
    r.return_amount,
    s.sales_amount
from {{ ref('fct_web_returns') }} r
join {{ ref('fct_web_sales') }} s
    on  s.order_number = r.order_number
    and s.item_sk      = r.item_sk
where r.return_quantity > s.quantity
   or r.return_amount   > s.sales_amount
