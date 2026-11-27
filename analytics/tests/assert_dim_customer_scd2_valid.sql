-- Her kişinin tek güncel versiyonu olmalı, versiyon aralıkları boşluksuz ve
-- çakışmasız art arda gelmeli, ilk versiyon 1900'den, son versiyon 9999'a kadar.
with v as (
    select
        *,
        lag(valid_to) over (partition by customer_unique_id order by version_number) as prev_valid_to
    from {{ ref('dim_customer') }}
)
select customer_unique_id, version_number, valid_from, valid_to, prev_valid_to, is_current
from v
where valid_from >= valid_to
   or (version_number = 1 and valid_from <> timestamp '1900-01-01')
   or (prev_valid_to is null and version_number <> 1)   -- her kişinin ilk satırı versiyon 1 olmalı
   or (version_number > 1 and valid_from <> prev_valid_to)
   or (is_current and valid_to <> timestamp '9999-12-31')
   or (not is_current and valid_to = timestamp '9999-12-31')
