-- Our monthly totals agree with the balance RTE publishes separately. Before 2021 the exchanges of
-- the two datasets do not cover the same perimeter (docs/methodology.md), hence a wider limit.
select *
from {{ ref('mart_monthly_reconciliation') }}
where
    abs(net_import_gap_gwh) > case
        when month_start >= date '2021-01-01' then {{ var('max_exchange_gap_gwh') }}
        else {{ var('max_exchange_gap_before_2021_gwh') }}
    end
    or abs(consumption_gap_pct) > {{ var('max_consumption_gap_pct') }}
