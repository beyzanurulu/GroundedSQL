-- Grain: site versiyonu (web_site_sk). Plandaki 6 tabloya ek; küçük ama "site" kırılımı sağlıyor.
-- Konum kolonları site_ önekiyle adlandırıldı: dim_customer'daki state/city/country ile
-- çakışmasınlar (metrik derleyicisi ve LLM için "state" tek anlama gelmeli).
select
    web_site_sk,
    web_site_id,
    site_name,
    site_class,
    manager,
    company_name,
    city                 as site_city,
    state                as site_state,
    country              as site_country,
    tax_percentage,
    rec_start_date,
    rec_end_date,
    rec_end_date is null as is_current
from {{ ref('stg_web_site') }}

union all

select -1, 'Unknown', 'Unknown', null, null, null, null, null, null, null, null, null, true
