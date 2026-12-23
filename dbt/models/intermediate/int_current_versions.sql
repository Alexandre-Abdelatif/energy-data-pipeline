-- The version to use for each day: the best nature first, then the last one received.
select
    local_date,
    batch_id,
    nature
from {{ ref('stg_batches') }}
qualify row_number() over (
    partition by local_date
    order by nature_rank desc, batch_id desc
) = 1
