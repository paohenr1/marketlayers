# MarketLayers

- Use original filings as the source of truth.
- Qualify by financial meaning and structure. Never hardcode issuers.
- Distinguish reported and calculated values.
- By default, return one value per metric and period using the latest available comparable inputs.
- Prefer a reported value that matches the metric. Otherwise calculate from existing facts before extending the filing reader.
- Parse once, reuse financial decisions across metrics and verify at boundaries.
- Get approval before building a separate retrieval, storage or verification workflow for one metric or issuer.
- Keep one authoritative copy. Remove superseded code, data and unused dependencies in the same change.
- Write no code comments except for intentional shortcuts. Use `shortcut: <current limit>, <condition that warrants an upgrade>`.
