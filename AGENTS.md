# MarketLayers

- Use original filings as the source of truth.
- Qualify by financial meaning and structure. Never hardcode issuers.
- Distinguish reported and calculated values.
- By default, return one value per metric and period using the latest available comparable inputs.
- Use the reported value when it matches the requested metric and period. Calculate only when necessary. Before adding or keeping a complex fallback, check that its coverage or accuracy gain justifies its cost.
- Before adding work, check whether the input, result or decision already exists. Eliminate, reuse or defer unnecessary work. Parse each document once per request, skip unrelated calculations and validate inputs at entry.
- Use temporary tests for individual fixes and delete them after verification. Keep a permanent test only for a general financial rule or essential public behavior the suite would otherwise miss. If a problem recurs across issuers, revisit the shared rule. Extend existing coverage first.
- Get approval before building a separate retrieval, storage or verification workflow for one metric or issuer.
- When a test fails during simplification, check the requirement before restoring code. Keep one implementation per decision and retire superseded code, tests, data and dependencies together.
- Review new abstractions and dependencies against a concrete need. Split by responsibility, never by size. Measure bottlenecks before optimizing.
- Write no code comments except for intentional shortcuts. Use `shortcut: <current limit>, <condition that warrants an upgrade>`.
