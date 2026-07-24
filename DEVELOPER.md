# Developer Documentation

## Design Goals

- Preserve original IDs and document structure
- Preserve Foundry macros (`@UUID`, `@Embed`, `&Reference`, inline rolls)
- Keep translations resilient to upstream dnd5e updates
- Prefer *mapping-first* + *converter-second* for maintainability

## Current status

Japanese body text is **placeholder only**:

- Names / short labels: `［仮］…` (hint text kept from scaffold source)
- Descriptions / journal text: `［日本語プレースホルダー］`
- Journal page `key` fields are kept in English for Babele matching
- Mapping schemas and converters are preserved

## Converters

- `activities` — translate activities by ID while preserving structure
- `mergeEffects` — merge effects without breaking IDs
- `advancementById` — translate advancement blocks by ID
- `journalEntryFullById` / `journalPagesById` — journal translation by ID
- `actorFullById` — actor + embedded items translation by ID

## Replacing placeholders

Edit files under `compendium/*.json`. Keep:

- Entry IDs (object keys)
- Activity / effect / advancement IDs
- Journal page `key` values
- Embedded macros and rolls
