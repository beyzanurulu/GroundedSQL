-- Fact'teki customer_key, sipariş anında geçerli olan versiyon olmalı.
-- Versiyonu customer_id üzerinden bağlıyoruz; bu test aynı sonucun tarih
-- aralığından da çıktığını, yani iki yolun tutarlı olduğunu doğruluyor.
select f.order_id, f.purchased_at, c.valid_from, c.valid_to
from {{ ref('fct_orders') }} f
join {{ ref('dim_customer') }} c using (customer_key)
where not (f.purchased_at >= c.valid_from and f.purchased_at < c.valid_to)
