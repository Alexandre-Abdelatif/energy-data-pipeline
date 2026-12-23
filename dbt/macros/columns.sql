{# Source column -> name in the models. Every value is a power in MW, except the CO2 rate. #}
{% macro measures() %}
    {{ return({
        'consommation': 'consumption_mw',
        'prevision_j1': 'forecast_day_ahead_mw',
        'nucleaire': 'nuclear_mw',
        'gaz': 'gas_mw',
        'charbon': 'coal_mw',
        'fioul': 'oil_mw',
        'hydraulique': 'hydro_mw',
        'pompage': 'pumping_mw',
        'eolien': 'wind_mw',
        'solaire': 'solar_mw',
        'bioenergies': 'bioenergy_mw',
        'ech_physiques': 'net_import_mw',
        'ech_comm_angleterre': 'trade_great_britain_mw',
        'ech_comm_espagne': 'trade_spain_mw',
        'ech_comm_italie': 'trade_italy_mw',
        'ech_comm_suisse': 'trade_switzerland_mw',
        'ech_comm_allemagne_belgique': 'trade_germany_belgium_mw',
        'taux_co2': 'co2_g_per_kwh',
    }) }}
{% endmacro %}

{# Text to number. "ND" means "not available". Anything else that is not a number stops the run. #}
{% macro to_number(column) -%}
    cast(nullif({{ column }}, 'ND') as double)
{%- endmacro %}

{# The three periods compared in the marts. #}
{% macro period(day) -%}
    case
        when year({{ day }}) <= 2021 then '2012-2021'
        when year({{ day }}) <= 2023 then '2022-2023'
        else 'since 2024'
    end
{%- endmacro %}

{# Average power over half-hours to energy in GWh. #}
{% macro gwh(column) -%}
    sum({{ column }}) * 0.5 / 1000
{%- endmacro %}
