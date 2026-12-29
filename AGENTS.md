# MarketLayers

- Use original filings as the source of truth.
- Qualify by financial meaning and structure. Never hardcode issuers.
- Distinguish reported and calculated values.
- By default, return one value per metric and period using the latest available comparable inputs.
- Prefer matching reported values, then calculate from existing facts. Extend extraction only when the coverage or accuracy gain justifies the cost.
- Parse once and reuse financial decisions. Skip unrelated calculations. Validate inputs at entry and test results through the public interface.
- Get approval before building a separate retrieval, storage or verification workflow for one metric or issuer.
- Keep one authoritative implementation per decision. Remove superseded code, tests, data and dependencies in the same change.
- Review new abstractions and dependencies against a concrete need. Split by responsibility, never by size. Measure bottlenecks before optimizing.
- Write no code comments except for intentional shortcuts. Use `shortcut: <current limit>, <condition that warrants an upgrade>`.
