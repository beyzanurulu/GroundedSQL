-- Kaggle'daki çeviri tablosunda 2 kategori eksik (13 ürün). Onları seed'den ekliyoruz.
select product_category_name as category_name_pt, product_category_name_english as category
from {{ source('olist', 'product_category_name_translation') }}
union all
select product_category_name, product_category_name_english
from {{ ref('category_translation_missing') }}
