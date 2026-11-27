-- Kargoya verilme sipariş tarihinden önce olamaz. Ham veride 166 sipariş bu
-- kuralı bozuyor (bilinen kaynak hatası, kargo tarihi teslim metriklerinde
-- kullanılmıyor). Uyarı olarak tutuyoruz: sayı artarsa fark edelim.
{{ config(severity='warn') }}
select order_id, purchased_at, shipped_at
from {{ ref('fct_orders') }}
where shipped_at < purchased_at
