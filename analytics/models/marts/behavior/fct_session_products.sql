-- Bir satır = bir oturumda etkileşilen bir ürün (session_id, product_id).
--
-- Neden var: fct_sessions'ta kategori yok, çünkü bir oturumda birçok kategoriden
-- ürün görülebiliyor. "Kategori bazında görüntülemeden satın almaya dönüşüm"
-- gibi huni metrikleri bu grain'de tanımlı: görüntülenen ürünlerin kaçı aynı
-- oturumda satın alınmış.
with session_product as (
    select
        session_id,
        product_id,
        count(*) filter (where event_type = 'view')     as view_count,
        count(*) filter (where event_type = 'cart')     as cart_count,
        count(*) filter (where event_type = 'purchase') as purchase_count,
        coalesce(sum(price) filter (where event_type = 'purchase'), 0) as purchase_amount
    from {{ ref('fct_events') }}
    where session_id is not null
    group by session_id, product_id
)

select
    sp.session_id,
    sp.product_id,
    s.user_id,
    s.session_date,          -- oturumun tarihi; fct_sessions ile aynı
    sp.view_count,
    sp.cart_count,
    sp.purchase_count,
    sp.view_count > 0        as has_view,
    sp.cart_count > 0        as has_cart,
    sp.purchase_count > 0    as has_purchase,
    sp.purchase_amount
from session_product sp
join {{ ref('fct_sessions') }} s using (session_id)
