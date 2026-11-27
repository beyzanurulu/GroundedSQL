-- Bir satır = bir ürün. Kategori ürün başına sabit; marka 137 üründe ay içinde
-- değişiyor, en son görüleni alıyoruz. Fiyat sık değiştiği için fact'te kalıyor.
with latest as (
    select
        product_id,
        arg_max(category_id, event_at)   as category_id,
        arg_max(category_code, event_at) as category_code,
        arg_max(brand, event_at)         as brand
    from {{ ref('stg_rees__events') }}
    group by 1
)

select
    product_id,
    category_id,
    coalesce(category_code, 'unknown')                 as category_code,
    coalesce(split_part(category_code, '.', 1), 'unknown') as category,     -- üst kategori
    coalesce(brand, 'unknown')                         as brand
from latest
