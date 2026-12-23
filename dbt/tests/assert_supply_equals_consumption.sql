-- Physics: consumption = production + net imports - pumping (pumping is published as negative).
-- Real-time data comes from telemetry and estimates, so its limit is wider.
select
    start_utc,
    nature,
    consumption_mw - (production_mw + pumping_mw + net_import_mw) as gap_mw
from {{ ref('fct_half_hourly') }}
where abs(gap_mw) > case nature
    when 'realtime' then {{ var('max_balance_gap_realtime_mw') }}
    else {{ var('max_balance_gap_mw') }}
end
