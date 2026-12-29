# MarketLayers

- Use original filings as the source of truth.
- Qualify by financial meaning and structure. Never hardcode issuers.
- Distinguish reported and calculated values.
- Parse once, reuse results and verify at boundaries.
- Keep one authoritative copy. Remove superseded code and data.
- Write no code comments except for intentional shortcuts. Use `shortcut: <current limit>, <condition that warrants an upgrade>`.
