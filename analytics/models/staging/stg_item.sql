-- Grain: ürün versiyonu (item_sk). Aynı item_id'nin fiyat/marka değişiminde yeni item_sk açılır.
select
    i_item_sk          as item_sk,
    i_item_id          as item_id,
    i_product_name     as product_name,
    i_item_desc        as item_desc,
    i_category_id      as category_id,
    i_category         as category,
    i_class_id         as class_id,
    i_class            as class,
    i_brand_id         as brand_id,
    i_brand            as brand,
    i_manufact_id      as manufacturer_id,
    i_manufact         as manufacturer,
    i_size             as size,
    i_color            as color,
    i_units            as units,
    i_container        as container,
    i_current_price    as current_price,
    i_wholesale_cost   as wholesale_cost,
    i_manager_id       as manager_id,
    i_rec_start_date   as rec_start_date,
    i_rec_end_date     as rec_end_date
from {{ source('raw', 'item') }}
