-- Same day as the peak published by RTE, and same level within the limit.
select *
from {{ ref('mart_yearly_peak_check') }}
where
    cast(peak_start_local as date) <> rte_peak_date
    or abs(peak_mw - rte_peak_mw) > {{ var('max_peak_gap_mw') }}
