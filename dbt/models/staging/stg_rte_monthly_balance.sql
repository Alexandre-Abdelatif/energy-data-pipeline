-- Monthly totals published by RTE. RTE counts exports as positive, we count imports as positive.
select
    cast(mois || '-01' as date) as month_start,
    cast(production_totale as double) as production_gwh,
    -cast(pompage as double) as pumping_gwh,
    -cast(solde_echanges_physiques as double) as net_import_gwh,
    cast(consommation_brute as double) as consumption_gwh
from {{ source('raw', 'rte_monthly_balance') }}
