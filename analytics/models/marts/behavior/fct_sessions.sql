-- Bir satır = bir oturum (user_session). Oturum günler arasında sürebildiği
-- için incremental değil, her seferinde fct_events'ten yeniden kuruluyor.
-- session_date = oturumun ilk olayının günü.
-- Oturum kimliği boş olan 2 olay oturum tablolarına alınmıyor (fct_events'te duruyorlar).
select
    session_id,
    -- ilk olayın kullanıcısı; aynı saniyede iki kullanıcı varsa küçük user_id (deterministik)
    arg_min(user_id, (event_at, user_id))                  as user_id,
    count(distinct user_id) > 1                            as has_multiple_users,  -- 348 oturum
    min(event_at)                                          as session_start,
    max(event_at)                                          as session_end,
    cast(min(event_at) as date)                            as session_date,
    date_diff('second', min(event_at), max(event_at))      as duration_seconds,
    count(*)                                               as event_count,
    count(distinct product_id)                             as product_count,
    count(*) filter (where event_type = 'view')            as view_count,
    count(*) filter (where event_type = 'cart')            as cart_count,
    count(*) filter (where event_type = 'purchase')        as purchase_count,
    bool_or(event_type = 'view')                           as has_view,
    bool_or(event_type = 'cart')                           as has_cart,
    bool_or(event_type = 'purchase')                       as has_purchase,
    coalesce(sum(price) filter (where event_type = 'purchase'), 0) as purchase_amount
from {{ ref('fct_events') }}
where session_id is not null
group by session_id
