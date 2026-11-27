-- Grain: kampanya. Kanal bayrakları 'Y'/'N'/NULL metin; boolean'a çeviriyoruz.
select
    p_promo_sk              as promo_sk,
    p_promo_id              as promo_id,
    p_promo_name            as promo_name,
    p_item_sk               as item_sk,
    p_start_date_sk         as start_date_sk,
    p_end_date_sk           as end_date_sk,
    p_cost                  as cost,
    p_response_target       as response_target,
    p_purpose               as purpose,
    p_channel_dmail   = 'Y' as is_channel_dmail,
    p_channel_email   = 'Y' as is_channel_email,
    p_channel_catalog = 'Y' as is_channel_catalog,
    p_channel_tv      = 'Y' as is_channel_tv,
    p_channel_radio   = 'Y' as is_channel_radio,
    p_channel_press   = 'Y' as is_channel_press,
    p_channel_event   = 'Y' as is_channel_event,
    p_channel_demo    = 'Y' as is_channel_demo,
    p_discount_active = 'Y' as is_discount_active
from {{ source('raw', 'promotion') }}
