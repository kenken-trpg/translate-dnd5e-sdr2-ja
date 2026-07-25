# Non-UUID Spanish / English body scan (2026-07-25)

Heuristic: strings without CJK, with Spanish stopwords / accents, after stripping `@UUID[...]`.

**Result: 0 hits** across `compendium/dnd5e.*.json`.

UUID custom labels were previously cleaned by `apply_srd2024_ja.py` ≥ 1.3.3 (non-CJK `{label}` removed).
