-- When does France import? One row per year.
select
    year(local_date) as year,
    count(*) as days,
    sum(hours_importing) as hours_importing,
    100 * sum(hours_importing) / sum(hours_in_day) as pct_hours_importing,
    sum(net_import_gwh) / 1000 as net_import_twh,
    sum(consumption_gwh) / 1000 as consumption_twh,
    sum(nuclear_gwh) / 1000 as nuclear_twh,
    1000 * sum(nuclear_gwh) / sum(hours_in_day) as avg_nuclear_mw,
    1000 * sum(wind_gwh + solar_gwh) / sum(hours_in_day) as avg_wind_solar_mw,
    1000 * sum(consumption_gwh) / sum(hours_in_day) as avg_consumption_mw,
    max(peak_consumption_mw) as peak_consumption_mw
from {{ ref('fct_daily') }}
group by all
