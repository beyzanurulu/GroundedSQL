{#
  dbt varsayılan olarak şema adını "<hedef_şema>_<özel_şema>" yapar (ör. main_marts).
  Ajanın ve dashboard'un sorgulayacağı adlar sade olsun diye özel şema adını
  olduğu gibi kullanıyoruz: staging, intermediate, marts, snapshots.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
