-- Oturum ve oturum-ürün tabloları olay sayısını birebir taşımalı
-- (oturum kimliği boş olan olaylar hariç).
select
    (select count(*) from {{ ref('fct_events') }} where session_id is not null)                       as events,
    (select sum(event_count) from {{ ref('fct_sessions') }})                as session_events,
    (select sum(view_count + cart_count + purchase_count) from {{ ref('fct_session_products') }}) as session_product_events
-- is distinct from: tablolardan biri boşsa sum() NULL döner, <> ile test sessizce geçerdi.
where events is distinct from session_events or events is distinct from session_product_events
