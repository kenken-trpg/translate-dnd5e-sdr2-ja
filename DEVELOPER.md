# Developer Documentation

## Design Goals

- Preserve original IDs and document structure
- Preserve Foundry macros (`@UUID`, `@Embed`, `&Reference`, inline rolls)
- Keep translations resilient to upstream dnd5e updates
- Prefer *mapping-first* + *converter-second* for maintainability
- Keep Babele `folders` in English; Japanese folder labels live in `lang/folders-ja.json`

## Converters

- `activities` — translate activities by ID while preserving structure
- `mergeEffects` — merge effects without breaking IDs
- `advancementById` — translate advancement blocks by ID
- `journalEntryFullById` / `journalPagesById` — journal translation by ID
- `actorFullById` — actor + embedded items + `tokenName` translation by ID

## Applying srd2024 Japanese translations

Read-only sources (never written, never committed into this repo):

- srd2024 JSON directory
- dnd5e `packs/_source` YAML (English name ↔ `_id`)

Paths are **required** via CLI or environment (no hardcoded machine paths):

| Purpose | CLI | Env |
|---------|-----|-----|
| srd2024 dir | `--srd2024` | `SRD2024_DIR` |
| dnd5e `_source` | `--dnd5e-source` | `DND5E_SOURCE_DIR` |
| this repo (optional) | `--repo` | `TRANSLATE_DND5E_JA_REPO` |

JA sources (read-only under `SRD2024_DIR`):

- Root `for_use_*_srd2024_*_ja_JP.json` (SRD)
- `PHB/for_use_*_phb2024_*_ja_JP.json`
- `DMG/for_use_*_dmg2024_*_ja_JP.json`

Per pack, sources are merged by English entry key (SRD → PHB → DMG; later overlays duplicates). Mapping to our Babele `_id` keys uses dnd5e YAML, same as before.

Quality guards (apply_srd2024_ja.py ≥ 1.3.1):

- Short English names: exact / normalized match only
- Known bad upstream labels (`Cardinal Directions`→`枢機卿の*`) fall back to English
- Pack overrides: creature `Tough` → `タフ` (feat Tough stays 追加HP)
- Nested accidental actor blobs under entries are stripped
- `folders-ja` override: `Appendices` → `付録`

```bash
python3 -m venv .venv
.venv/bin/pip install pyyaml

export SRD2024_DIR=/path/to/srd2024
export DND5E_SOURCE_DIR=/path/to/dnd5e/packs/_source

.venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py
.venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py --dry-run
.venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py --verify-only
```

Outputs:

- `compendium/dnd5e.*.json` — Babele translations (`folders` stay English)
- `lang/folders-ja.json` — Japanese folder label table (separate)
- `dev-tools/reports/apply_srd2024_ja_report.json`

Unmatched entries (heroes, Ice Knife, etc.) and `monsterfeatures24` remain placeholders.

## Applying 2014 official JP glossary

Official terminology table (read-only; never committed from Downloads):

- CLI `--glossary` or env `DND_GLOSSARY_JP`
- Requires `--dnd5e-source` / `DND5E_SOURCE_DIR` for English name ↔ `_id`

```bash
export DND_GLOSSARY_JP=/path/to/DnD_Glossary_JP_utf8.txt
export DND5E_SOURCE_DIR=/path/to/dnd5e/packs/_source
.venv/bin/python dev-tools/buildScripts/apply_glossary_jp.py
.venv/bin/python dev-tools/buildScripts/apply_glossary_jp.py --verify-only
```

What it does (deterministic, exact match only):

- Fill `［仮］…` entry / item / page names when YAML English has a glossary hit
- Fill empty `lang/folders-ja.json` values
- Does **not** overwrite already-translated Japanese from srd2024
- Does **not** invent description prose

Audit outputs:

- `dev-tools/reports/apply_glossary_jp_report.json`
- `lang/glossary-2014-jp.lookup.json` (normalized EN→JP winner per duplicate policy)

## Restoring leftover placeholders to English

Replace remaining `［仮］…` / `［日本語プレースホルダー］` with **original English** looked up by `_id` / English keys (not reverse-translation from Spanish).

```bash
export DND5E_SOURCE_DIR=/path/to/dnd5e/packs/_source
export SRD2024_DIR=/path/to/srd2024   # optional but recommended (English-keyed journals)
.venv/bin/python dev-tools/buildScripts/restore_english_from_source.py \
  --english-keys-json /path/to/english-keyed-actors.json \
  --es-compendium /path/to/translate-dnd5e-sdr2-es/compendium/dnd5e.actors24.json
.venv/bin/python dev-tools/buildScripts/restore_english_from_source.py --verify-only
```

Lookup order (deterministic):

1. dnd5e YAML by Foundry `_id` (and effect → parent document name)
2. Actor YAML embeds matched by effect IDs / `@UUID` targets
3. English-keyed packs (`SRD2024_DIR` / `--english-keys-json`) via `mm*` ID ↔ English name prefix
4. Optional Spanish babel descriptions: number fingerprint only (never copies Spanish text)

Report: `dev-tools/reports/restore_english_from_source_report.json`
