-- Grain: kampanya.
-- channel: kampanyanın ilk aktif ('Y') kanal bayrağı. TPC-DS verisinde pratikte sadece
-- direct mail kullanılıyor (~%53), geri kalan kampanyaların hiçbir kanalı yok -> 'none'.
select
    promo_sk,
    promo_id,
    promo_name,
    case
        when is_channel_dmail   then 'direct_mail'
        when is_channel_email   then 'email'
        when is_channel_catalog then 'catalog'
        when is_channel_tv      then 'tv'
        when is_channel_radio   then 'radio'
        when is_channel_press   then 'press'
        when is_channel_event   then 'event'
        when is_channel_demo    then 'demo'
        else 'none'
    end                                   as channel,
    coalesce(purpose, 'Unknown')          as purpose,
    coalesce(is_discount_active, false)   as is_discount_active,
    cost,
    response_target,
    start_date_sk,
    end_date_sk
from {{ ref('stg_promotion') }}

union all

select -1, 'Unknown', 'Unknown', 'Unknown', 'Unknown', false, null, null, null, null
