-- One row per half-hour that really existed: 48 a day, 46 in March and 50 in October.
-- Incremental: a day is rebuilt when its best version is not the one already in the table. New days
-- and late corrections, even of an old day, therefore follow the same path.
{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='local_date',
    on_schema_change='fail'
) }}

with days_to_build as (
    select *
    from {{ ref('int_current_versions') }}
    {% if is_incremental() %}
    where batch_id not in (select distinct batch_id from {{ this }})
    {% endif %}
),

slots as (
    select
        local_date,
        batch_id,
        nature,
        unnest(generate_series(
            timezone('UTC', timezone('Europe/Paris', cast(local_date as timestamp))),
            timezone('UTC', timezone('Europe/Paris', cast(local_date + 1 as timestamp)))
                - interval 30 minute,
            interval 30 minute
        )) as start_utc
    from days_to_build
),

-- Real-time data has two quarters per half-hour, consolidated data has one measured value.
half_hours as (
    select
        batch_id,
        time_bucket(interval 30 minute, quarter_start_utc) as start_utc,
        {% for name in measures().values() %}
        avg({{ name }}) as {{ name }}{{ "," if not loop.last }}
        {% endfor %}
    from {{ ref('stg_eco2mix') }}
    where batch_id in (select batch_id from days_to_build)
    group by all
),

joined as (
    select
        slots.*,
        timezone('Europe/Paris', timezone('UTC', slots.start_utc)) as start_local,
        half_hours.* exclude (batch_id, start_utc),
        half_hours.consumption_mw is null as is_empty,
        -- second passage of the clock between 02:00 and 03:00 in October
        timezone('Europe/Paris', timezone('UTC', slots.start_utc - interval 1 hour))
            = timezone('Europe/Paris', timezone('UTC', slots.start_utc)) as is_repeated_hour
    from slots
    left join half_hours using (batch_id, start_utc)
),

-- The hour the source leaves out in October is filled with a straight line between its two
-- neighbours. No other gap is filled.
filled as (
    select
        local_date,
        batch_id,
        nature,
        start_utc,
        start_local,
        case
            when is_empty and is_repeated_hour then 'interpolated'
            when is_empty then 'missing'
            else 'published'
        end as status,
        {% for name in measures().values() %}
        case
            when not (is_empty and is_repeated_hour) then {{ name }}
            when minute(start_utc) = 0
                then (2 * lag({{ name }}) over day_order + lead({{ name }}, 2) over day_order) / 3
            else (lag({{ name }}, 2) over day_order + 2 * lead({{ name }}) over day_order) / 3
        end as {{ name }}{{ "," if not loop.last }}
        {% endfor %}
    from joined
    window day_order as (partition by local_date order by start_utc)
)

select
    *,
    nuclear_mw + gas_mw + coal_mw + oil_mw + hydro_mw + wind_mw + solar_mw + bioenergy_mw
        as production_mw,
    consumption_mw - nuclear_mw - wind_mw - solar_mw as remaining_demand_mw,
    net_import_mw > 0 as is_importing
from filled
