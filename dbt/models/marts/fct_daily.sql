-- One row per day, in energy.
select
    local_date,
    any_value(nature) as nature,
    count(*) / 2 as hours_in_day,
    count(*) filter (where status = 'missing') as missing_half_hours,
    count(*) filter (where status = 'interpolated') as interpolated_half_hours,
    {{ gwh('consumption_mw') }} as consumption_gwh,
    {{ gwh('production_mw') }} as production_gwh,
    {{ gwh('nuclear_mw') }} as nuclear_gwh,
    {{ gwh('wind_mw') }} as wind_gwh,
    {{ gwh('solar_mw') }} as solar_gwh,
    {{ gwh('hydro_mw') }} as hydro_gwh,
    {{ gwh('gas_mw') }} as gas_gwh,
    {{ gwh('coal_mw + oil_mw') }} as coal_oil_gwh,
    {{ gwh('bioenergy_mw') }} as bioenergy_gwh,
    {{ gwh('pumping_mw') }} as pumping_gwh,
    {{ gwh('net_import_mw') }} as net_import_gwh,
    count(*) filter (where is_importing) / 2 as hours_importing,
    max(consumption_mw) as peak_consumption_mw,
    avg(nuclear_mw) as avg_nuclear_mw,
    avg(remaining_demand_mw) as avg_remaining_demand_mw
from {{ ref('fct_half_hourly') }}
group by local_date
