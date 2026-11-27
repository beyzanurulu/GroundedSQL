-- Grain: site versiyonu (web_site_sk). Aynı web_site_id'nin birden fazla versiyonu olabilir.
select
    web_site_sk         as web_site_sk,
    web_site_id         as web_site_id,
    web_name            as site_name,
    web_class           as site_class,
    web_manager         as manager,
    web_company_name    as company_name,
    web_city            as city,
    web_state           as state,
    web_country         as country,
    web_tax_percentage  as tax_percentage,
    web_open_date_sk    as open_date_sk,
    web_close_date_sk   as close_date_sk,
    web_rec_start_date  as rec_start_date,
    web_rec_end_date    as rec_end_date
from {{ source('raw', 'web_site') }}
