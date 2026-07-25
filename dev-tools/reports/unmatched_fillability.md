# Unmatched English names — fillability (2026-07-25)

Based on `apply_srd2024_ja_report.json` unmatched IDs vs srd2024/PHB/DMG keys and 2014 glossary.

## Unused JA files (not in PACK_SOURCES)

| File | Contents | Useful for unmatched? |
|------|----------|------------------------|
| `DMG/..._dmg2024_1_ja_JP.json` | Bastion rooms (Arcane Study, Armory, …) | No — not in our packs |
| `DMG/..._dmg2024_4_ja_JP.json` | Misc creature/item features | No meaningful overlap with unmatched |
| `DMG/..._dmg2024_5_ja_JP.json` | Maps / locations | No |

## By pack

### equipment24 (13 unmatched)

| English | In PHB/DMG/SRD keys? | Glossary | Fill path |
|---------|----------------------|----------|-----------|
| Central / Left / Right Pouch | No | `pouch`→ポーチ only | Pattern/hand: 中央/左/右ポーチ（親バッグ部品） |
| Spell Scroll, Nth Level (1–9) | No | `Spell Scroll`→呪文の巻物 | **Done (v1.3.5):** `呪文の巻物（Nレベル）` |
| Pipe of Smoke Monsters | (already JA in babel) | — | Done |

**Conclusion:** Not fillable from remaining PHB/DMG JSON. Use glossary **pattern** or a tiny local override map.

### actors24 (49 unmatched)

All sample-hero premades (`Akra`, `Quillathe`, …) and `Nothic`:

- Not in PHB/DMG/SRD English entry keys (heroes are level-suffixed IDs).
- **Names already Japanese** via glossary (`アクラ`, `クィルラセ`, …).
- Apply “unmatched” only means no srd2024 JA **entry blob** (biography/items) for that hero key.

**Conclusion:** Display names OK. Full JA biographies/items need hero-specific JA source (not in current PHB/DMG files).

### content24 (6 unmatched)

| Current name | Fillable? |
|--------------|-----------|
| How to Use a Monster | **Done (v1.3.5):** page-key match → `モンスターの使い方` + JA pages |
| 付録：* / はじめに | Already JA (id_guess / prior apply) |

### tables24 (7 unmatched)

Already Japanese names in babel (prior looser match). Current unmatched = no YAML name in index for truncated `mm*` ids. **Do not re-fill from unused DMG files.**

## Recommended next fills (if desired)

1. Local pattern map for Spell Scroll levels + three Pouches (glossary-based).
2. content24: match `mmMonsterManual1` via English-key catalog / page keys → `モンスターの使い方`.
3. Leave hero biographies until a dedicated JA actor pack exists.
