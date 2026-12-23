-- Half-hours of real-time data where a measure is probably wrong. RTE corrects them when it
-- consolidates the month, so they are listed and do not stop the run.
{{ config(severity='warn') }}
select
    start_utc,
    consumption_mw - (production_mw + pumping_mw + net_import_mw) as gap_mw
from {{ ref('fct_half_hourly') }}
where nature = 'realtime' and abs(gap_mw) > {{ var('max_balance_gap_mw') }}
