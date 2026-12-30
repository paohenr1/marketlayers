# Efficiency checklist

Follow one representative request from input to result. Use only the questions that apply.

| Area | What to check |
|---|---|
| Acquisition | Which requests, downloads or reads could the caller skip? |
| Processing | Does the same input get parsed, scanned or traversed repeatedly? |
| Computation | Which results are recalculated, discarded or produced before anyone needs them? |
| Decisions | Where do we repeat validation or classification on unchanged inputs within the same trust boundary? |
| Lookups | Does each item trigger another search, query or network call? |
| Data movement | Which copies, conversions or serialization steps serve no caller? |
| Memory | What drives peak memory? What stays allocated after the work ends? |
| Caching | What causes misses, stale results or unnecessary rebuilding? Would reusing an existing result suffice? |
| Concurrency | Where do locks, queues, retries or idle waits block progress? |
| Scaling | When the input doubles, which operations grow disproportionately? |
| Architecture | Which layers or process boundaries only pass data through? |
| Contribution | What correct results does each fallback recover? What errors does each safeguard prevent? |

For a company history, stream filings with their linked exhibits. Compare the first lookup, a new `Company` using the disk cache and repeated queries on the same instance. Count documents read and parsed separately.

Prioritize costs that matter to the caller. Compare equivalent inputs and outputs before and after a change. Fewer operations alone do not prove a speedup.
