-- Kategori İngilizce. Kategorisi boş olan 610 ürün ve çeviride eşleşmeyenler 'unknown'.
select
    p.product_id,
    coalesce(t.category, 'unknown')         as product_category,
    coalesce(p.category_name_pt, 'unknown') as product_category_pt,
    p.name_length,
    p.description_length,
    p.photos_qty,
    p.weight_g,
    p.length_cm,
    p.height_cm,
    p.width_cm
from {{ ref('stg_olist__products') }} p
left join {{ ref('stg_olist__category_translation') }} t using (category_name_pt)
