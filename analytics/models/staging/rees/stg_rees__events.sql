select
    event_time                 as event_at,     -- UTC
    cast(event_time as date)   as event_date,
    event_type,                                 -- view / cart / purchase
    product_id,
    category_id,
    category_code,                              -- ör. electronics.smartphone; ~%30 boş
    brand,                                      -- ~%15 boş
    price,
    user_id,
    user_session               as session_id
from {{ source('rees', 'events') }}
