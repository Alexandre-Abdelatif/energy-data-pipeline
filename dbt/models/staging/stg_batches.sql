-- One row per version of a day, with a rank: definitive data wins over consolidated data,
-- which wins over real-time data.
select
    batch_id,
    dataset,
    day as local_date,
    case nature
        when 'Données définitives' then 'definitive'
        when 'Données consolidées' then 'consolidated'
        when 'Données temps réel' then 'realtime'
    end as nature,
    case nature
        when 'Données définitives' then 3
        when 'Données consolidées' then 2
        when 'Données temps réel' then 1
    end as nature_rank,
    loaded_at
from {{ source('raw', 'batches') }}
