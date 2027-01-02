# MarketLayers

- Use original filings as the source of truth.
- Identify financial concepts from statement structure, standard tags and dimensions first. When these are insufficient, use a small shared vocabulary of financial concepts. Never hardcode issuers or enumerate individual products.
- Distinguish reported and calculated values.
- By default, return one value per metric and period using the latest available comparable inputs.
- Favor coverage over marginal gains in precision. Use reasonable approximations that preserve financial meaning. Leave a value missing if the result would materially mislead.
- Follow [the financial methodology](docs/methodology.md). Use the first qualifying reported value in priority order. Once a reported amount qualifies, do not reconstruct, reconcile or adjust it from its components. Use components only for other requested values or when the total is unavailable.
- Share calculations across issuers and industries. Keep distinct rules only where financial meaning differs. Measure the coverage or accuracy gained before adding or retaining a fallback classification or complex calculation.
- Validate inputs at entry, parse each document once per request and skip unrelated calculations. Reuse existing inputs, results and decisions. Prefer in-memory checks. Keep temporary files across active phases when they avoid repeated work, then remove them when that work is complete. If normal processing leaves an input missing, apply the next approved fallback using the facts and classifications already available. Never retrieve additional filings, rescan documents, search unrelated disclosures, retain extra intermediate data or add validation solely to prove an input is absent.
- Use temporary tests for individual fixes and delete them after verification. Keep the permanent suite focused on essential public behavior and fundamental financial rules. Add coverage only when a recurring problem or a demonstrated failure exposes a gap in that core. Extend existing coverage first.
- Get approval before building a separate retrieval, storage or verification workflow for one metric or issuer.
- For coverage reviews, consult the local coverage notes when available. Reuse a verified disclosure gap only for the same filing, period and metric while the evidence and methodology still apply. Keep these notes private and independent of production logic.
- Implement approved decisions and retire superseded logic, tests and documentation in the same change. Check differences against the methodology before restoring old behavior. Reopen a decision only when new evidence materially changes it.
- Review new abstractions and dependencies against a concrete need. Split by responsibility, never by size. Measure bottlenecks before optimizing.
- Write no code comments except for intentional shortcuts. Use `shortcut: <current limit>, <condition that warrants an upgrade>`.
