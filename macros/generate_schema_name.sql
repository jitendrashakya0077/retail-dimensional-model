{#
  Use the custom schema name as-is instead of prefixing it with the target
  schema. Without this, `+schema: marts` becomes main_marts, which is noise in
  every query anyone writes by hand.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
