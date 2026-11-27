-- Olay fiyatı negatif olamaz. (0 olabilir: olayların ~%0,2'sinde fiyat 0.)
select * from {{ ref('fct_events') }} where price < 0
