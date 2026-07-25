#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apply_srd2024_ja.py — Deterministic merge of srd2024 JA translations into Babele JSON.

Design rules (fixed; do not change without bumping SCRIPT_VERSION):
1. Read-only: srd2024/ and dnd5e/packs/_source (never written).
2. Write-only: this module's compendium/*.json, lang/folders-ja.json, report.
3. Entry keys in output remain Foundry _ids already present in our module.
4. English-name → _id via dnd5e YAML; unmatched our entries keep placeholders.
5. Duplicate English names: apply the same JA entry to every our _id that maps to it.
6. Nested pages/items: resolve English name → nested _id via YAML, then merge.
7. Fuzzy match only against still-unused JA keys; deterministic tie-break.
8. actors.description (JA) → biography (Babele); tokenName copied when present.
9. spells.materials copied when present; mapping added for system.materials.value.
10. effects / advancement: keep our empty objects if JA omits them.
11. compendium folders stay English (key == value); JA folder labels go to lang/folders-ja.json.
12. External paths come from CLI flags or env vars (no hardcoded machine paths).
13. entry.folder values stay English original folder names (never JA / ES / placeholders).

Usage:
  export SRD2024_DIR=/path/to/srd2024
  export DND5E_SOURCE_DIR=/path/to/dnd5e/packs/_source
  .venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py
  .venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py \\
      --srd2024 /path/to/srd2024 \\
      --dnd5e-source /path/to/dnd5e/packs/_source
  .venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py --dry-run
  .venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py --verify-only

JA sources per pack (relative to SRD2024_DIR): SRD root file first, then PHB/, then DMG/.
Later files overlay the same English entry key (PHB/DMG win over SRD for duplicates).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import yaml

SCRIPT_VERSION = "1.3.2"
FUZZY_MIN_RATIO = 0.90
ID_GUESS_MIN_RATIO = 0.85
# Short English names: exact / normalized only (no fuzzy / id_guess / greedy).
SHORT_NAME_MAX_CHARS = 12
SHORT_NAME_MAX_WORDS = 1
GREEDY_MIN_RATIO = 0.88

# Known bad JA display names in upstream packs (MT / wrong sense).
# When JA name is in this set for the English key, keep the English name instead
# (unless a pack-specific override below applies).
BAD_JA_NAME_FOR_ENGLISH: dict[str, set[str]] = {
    "Cardinal Directions": {"枢機卿の指示", "枢機卿の指令"},
}

# Pack-specific display names when upstream JA reused the wrong sense.
# Feat Tough = 追加HP (keep upstream / glossary). Creature Tough = タフ.
PACK_JA_NAME_OVERRIDES: dict[str, dict[str, str]] = {
    "actors24": {
        "Tough": "タフ",
    },
}

# folders-ja: force correct labels; never trust upstream for these keys.
FOLDER_JA_OVERRIDES: dict[str, str] = {
    "Appendices": "付録",
}

# Actor entry keys that are real Babele fields (not nested document blobs).
ACTOR_ENTRY_FIELD_KEYS = frozenset(
    {
        "name",
        "description",
        "biography",
        "materials",
        "folder",
        "tokenName",
        "activities",
        "effects",
        "advancement",
        "items",
        "pages",
        "systemText",
        "key",
        "results",
    }
)

# Default repo only (portable). External sources MUST come from CLI or env.
DEFAULT_REPO = Path(__file__).resolve().parents[2]
ENV_SRD2024 = "SRD2024_DIR"
ENV_DND5E_SOURCE = "DND5E_SOURCE_DIR"
ENV_REPO = "TRANSLATE_DND5E_JA_REPO"

# Relative to SRD2024_DIR. Order matters: later overlays same English key.
PACK_SOURCES: dict[str, list[str]] = {
    "classes24": [
        "for_use_dnd-5e-srd-class-features_srd2024_1_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_1_ja_JP.json",
    ],
    "origins24": [
        "for_use_dnd-5e-srd-class-features_srd2024_2_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_3_ja_JP.json",
    ],
    "equipment24": [
        "for_use_dnd-5e-srd-class-features_srd2024_3_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_6_ja_JP.json",
        "DMG/for_use_dnd-5e-srd-class-features_dmg2024_3_ja_JP.json",
    ],
    "tables24": [
        "for_use_dnd-5e-srd-class-features_srd2024_4_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_7_ja_JP.json",
        "DMG/for_use_dnd-5e-srd-class-features_dmg2024_6_ja_JP.json",
    ],
    "feats24": [
        "for_use_dnd-5e-srd-class-features_srd2024_5_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_2_ja_JP.json",
    ],
    "spells24": [
        "for_use_dnd-5e-srd-class-features_srd2024_6_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_4_ja_JP.json",
    ],
    "actors24": [
        "for_use_dnd-5e-srd-class-features_srd2024_7_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_5_ja_JP.json",
        "DMG/for_use_dnd-5e-srd-class-features_dmg2024_ja_JP.json",
    ],
    "content24": [
        "for_use_dnd-5e-srd-class-features_srd2024_ja_JP.json",
        "PHB/for_use_dnd-5e-srd-class-features_phb2024_ja_JP.json",
        "DMG/for_use_dnd-5e-srd-class-features_dmg2024_2_ja_JP.json",
    ],
}

# Packs present in our module but not in srd2024
SKIP_PACKS = ("monsterfeatures24",)

PLACEHOLDER_NAME_PREFIX = "［仮］"
PLACEHOLDER_BODY = "［日本語プレースホルダー］"


# ---------------------------------------------------------------------------
# Normalization / fuzzy matching (deterministic)
# ---------------------------------------------------------------------------

def normalize_name(s: str) -> str:
    s = s.strip().lower()
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    s = s.replace("'", "")
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s


def id_to_guess_name(oid: str) -> str:
    """Deterministic English-ish guess from Foundry id (fallback only)."""
    s = re.sub(r"0+$", "", oid)
    s = re.sub(r"^(mm|phb|dmg|srd|td)", "", s, flags=re.I)
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", s)
    return " ".join(parts)


def fuzzy_pick(query: str, candidates: list[str], min_ratio: float) -> str | None:
    """Pick best candidate by SequenceMatcher ratio; tie → lexicographically smallest."""
    if not candidates:
        return None
    scored: list[tuple[float, str]] = []
    qn = normalize_name(query)
    ql = query.lower()
    for c in candidates:
        cn = normalize_name(c)
        # Prefer normalized equality as perfect
        if qn and qn == cn:
            ratio = 1.0
        else:
            ratio = SequenceMatcher(None, ql, c.lower()).ratio()
            ratio_n = SequenceMatcher(None, qn, cn).ratio() if qn and cn else 0.0
            ratio = max(ratio, ratio_n)
        scored.append((ratio, c))
    scored.sort(key=lambda t: (-t[0], t[1]))
    best_ratio, best = scored[0]
    if best_ratio < min_ratio:
        return None
    return best


def is_short_english_name(name: str) -> bool:
    """Single short token — too ambiguous for fuzzy / greedy matching."""
    words = [w for w in name.strip().split() if w]
    if len(words) > SHORT_NAME_MAX_WORDS:
        return False
    return len(name.strip()) <= SHORT_NAME_MAX_CHARS


def display_name_from_ja(
    english_key: str | None,
    ja_name: str | None,
    *,
    pack: str | None = None,
) -> str | None:
    """
    Return JA display name.
    - Pack override wins (e.g. actors24 Tough → タフ)
    - Else known-bad upstream labels fall back to English key
    - Else keep JA name
    """
    if english_key and pack:
        override = PACK_JA_NAME_OVERRIDES.get(pack, {}).get(english_key)
        if override:
            return override
    if not isinstance(ja_name, str):
        return ja_name
    if english_key and ja_name in BAD_JA_NAME_FOR_ENGLISH.get(english_key, set()):
        return english_key
    return ja_name

def token_overlap_ok(a: str, b: str) -> bool:
    """Require at least one significant shared token (blocks cardinal≠枢機卿 style only partially)."""
    ta = {t for t in re.findall(r"[a-z0-9]+", a.lower()) if len(t) >= 3}
    tb = {t for t in re.findall(r"[a-z0-9]+", b.lower()) if len(t) >= 3}
    if not ta or not tb:
        return True
    return bool(ta & tb)


# ---------------------------------------------------------------------------
# YAML index builders
# ---------------------------------------------------------------------------

@dataclass
class PackIndex:
    id_to_name: dict[str, str] = field(default_factory=dict)
    # journal_id -> { page_english_name -> page_id }
    journal_pages: dict[str, dict[str, str]] = field(default_factory=dict)
    # actor_id -> { item_english_name -> item_id }
    actor_items: dict[str, dict[str, str]] = field(default_factory=dict)
    # document_id -> English folder name (for entry.folder)
    id_to_folder_name: dict[str, str] = field(default_factory=dict)


def load_yaml_file(path: Path) -> Any | None:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def build_pack_index(source_root: Path, pack: str) -> PackIndex:
    idx = PackIndex()
    root = source_root / pack
    if not root.is_dir():
        return idx

    folder_id_to_name: dict[str, str] = {}
    for path in sorted(root.rglob("_folder.yml")):
        data = load_yaml_file(path)
        if isinstance(data, dict) and data.get("_id") and data.get("name"):
            folder_id_to_name[str(data["_id"])] = str(data["name"])
            idx.id_to_name[str(data["_id"])] = str(data["name"])

    for path in sorted(root.rglob("*.yml")):
        if path.name == "_folder.yml":
            continue

        data = load_yaml_file(path)
        if not isinstance(data, dict):
            continue

        _id = data.get("_id")
        name = data.get("name")
        if _id and name:
            idx.id_to_name[str(_id)] = str(name)

        # entry.folder must stay English original folder name
        if _id and data.get("folder") is not None:
            folder_ref = str(data["folder"])
            if folder_ref in folder_id_to_name:
                idx.id_to_folder_name[str(_id)] = folder_id_to_name[folder_ref]
            else:
                # some sources may already store the folder name
                idx.id_to_folder_name[str(_id)] = folder_ref

        # Journal pages
        pages = data.get("pages")
        if _id and isinstance(pages, list):
            page_map: dict[str, str] = {}
            for page in pages:
                if not isinstance(page, dict):
                    continue
                pid = page.get("_id")
                pname = page.get("name")
                if pid and pname:
                    page_map[str(pname)] = str(pid)
            if page_map:
                idx.journal_pages[str(_id)] = page_map

        # Actor embedded items
        items = data.get("items")
        if _id and isinstance(items, list):
            item_map: dict[str, str] = {}
            for item in items:
                if not isinstance(item, dict):
                    continue
                iid = item.get("_id")
                iname = item.get("name")
                if iid and iname:
                    item_map[str(iname)] = str(iid)
            if item_map:
                idx.actor_items[str(_id)] = item_map

    return idx


# ---------------------------------------------------------------------------
# Name resolution: our_id -> JA english key
# ---------------------------------------------------------------------------

@dataclass
class ResolveStats:
    exact: int = 0
    normalized: int = 0
    fuzzy: int = 0
    id_guess: int = 0
    unmatched: int = 0
    unmatched_ids: list[str] = field(default_factory=list)
    matched: dict[str, str] = field(default_factory=dict)  # our_id -> ja_key
    unused_ja_keys: list[str] = field(default_factory=list)


def resolve_entries(
    our_ids: list[str],
    id_to_name: dict[str, str],
    ja_keys: set[str],
) -> ResolveStats:
    stats = ResolveStats()
    unused = set(ja_keys)
    # name -> list of our ids (deterministic sorted)
    name_to_our: dict[str, list[str]] = {}
    for oid in our_ids:
        en = id_to_name.get(oid)
        if en:
            name_to_our.setdefault(en, []).append(oid)

    # Phase 1: exact English name from YAML
    pending: list[str] = []
    for oid in our_ids:
        en = id_to_name.get(oid)
        if en and en in ja_keys:
            stats.matched[oid] = en
            stats.exact += 1
            unused.discard(en)
        else:
            pending.append(oid)

    # Phase 2: normalized match against unused
    still: list[str] = []
    norm_index: dict[str, list[str]] = {}
    for k in sorted(unused):
        norm_index.setdefault(normalize_name(k), []).append(k)

    for oid in pending:
        en = id_to_name.get(oid)
        query = en or ""
        if not query:
            still.append(oid)
            continue
        n = normalize_name(query)
        cands = norm_index.get(n, [])
        if len(cands) == 1:
            ja_key = cands[0]
            stats.matched[oid] = ja_key
            stats.normalized += 1
            unused.discard(ja_key)
            # rebuild not needed if we discard; remove from norm_index
            norm_index[n] = [c for c in cands if c != ja_key]
        elif len(cands) > 1:
            # deterministic: lexicographically smallest
            ja_key = sorted(cands)[0]
            stats.matched[oid] = ja_key
            stats.normalized += 1
            unused.discard(ja_key)
            norm_index[n] = [c for c in cands if c != ja_key]
        else:
            still.append(oid)

    # Phase 3: fuzzy against remaining unused (YAML English name)
    pending2: list[str] = []
    for oid in still:
        en = id_to_name.get(oid)
        if not en:
            pending2.append(oid)
            continue
        if is_short_english_name(en):
            pending2.append(oid)
            continue
        pick = fuzzy_pick(en, sorted(unused), FUZZY_MIN_RATIO)
        if pick and token_overlap_ok(en, pick):
            stats.matched[oid] = pick
            stats.fuzzy += 1
            unused.discard(pick)
        else:
            pending2.append(oid)

    # Phase 4: fuzzy / id-guess against unused
    pending3: list[str] = []
    for oid in pending2:
        en = id_to_name.get(oid)
        guess = en or id_to_guess_name(oid)
        if not guess or (en and is_short_english_name(en)) or (not en and is_short_english_name(guess)):
            pending3.append(oid)
            continue
        pick = fuzzy_pick(guess, sorted(unused), ID_GUESS_MIN_RATIO)
        if pick and token_overlap_ok(guess, pick):
            stats.matched[oid] = pick
            stats.id_guess += 1
            unused.discard(pick)
        else:
            pending3.append(oid)

    # Phase 5: greedy bipartite assignment for leftovers (deterministic).
    # Covers truncated ids like mmAnimatedObject → "Animated Object Catalysts".
    pairs: list[tuple[float, str, str]] = []
    for oid in pending3:
        en = id_to_name.get(oid)
        if en and is_short_english_name(en):
            continue
        guess = en or id_to_guess_name(oid)
        if not guess or is_short_english_name(guess):
            continue
        gl = guess.lower()
        gn = normalize_name(guess)
        for jk in unused:
            if not token_overlap_ok(guess, jk):
                continue
            ratio = SequenceMatcher(None, gl, jk.lower()).ratio()
            jn = normalize_name(jk)
            if gn and jn:
                ratio = max(ratio, SequenceMatcher(None, gn, jn).ratio())
                # prefix bonus when id truncates the English name (min length guard)
                if len(gn) >= 8 and len(jn) >= 8 and (gn.startswith(jn) or jn.startswith(gn)):
                    ratio = max(ratio, 0.86)
            pairs.append((ratio, oid, jk))
    pairs.sort(key=lambda t: (-t[0], t[1], t[2]))
    claimed_oids: set[str] = set()
    for ratio, oid, jk in pairs:
        if ratio < GREEDY_MIN_RATIO:
            break
        if oid in claimed_oids or jk not in unused:
            continue
        stats.matched[oid] = jk
        stats.id_guess += 1
        unused.discard(jk)
        claimed_oids.add(oid)

    for oid in pending3:
        if oid not in stats.matched:
            stats.unmatched += 1
            stats.unmatched_ids.append(oid)

    stats.unused_ja_keys = sorted(unused)
    stats.unmatched_ids.sort()
    return stats


def resolve_nested(
    english_map: dict[str, str],
    ja_nested: dict[str, Any],
    our_nested_ids: set[str],
) -> tuple[dict[str, str], list[str]]:
    """
    Map JA nested english keys -> our nested ids that exist.
    Returns (ja_key -> our_id, unmatched_ja_keys).
    """
    unused_ja = set(ja_nested.keys())
    mapping: dict[str, str] = {}

    # Invert english_map: name -> id (only ids we have)
    name_to_id = {n: i for n, i in english_map.items() if i in our_nested_ids}
    # Also id_to_name for fuzzy from our side
    id_to_name = {i: n for n, i in english_map.items()}

    # exact by english name
    for name, iid in sorted(name_to_id.items(), key=lambda t: t[0]):
        if name in unused_ja and iid not in mapping.values():
            mapping[name] = iid
            unused_ja.discard(name)

    # normalized
    still_names = sorted(unused_ja)
    for jname in still_names:
        n = normalize_name(jname)
        cands = [nm for nm, iid in name_to_id.items() if normalize_name(nm) == n and iid not in mapping.values()]
        if not cands:
            continue
        nm = sorted(cands)[0]
        mapping[jname] = name_to_id[nm]
        unused_ja.discard(jname)

    # fuzzy remaining JA keys against remaining English names whose ids unused
    used_ids = set(mapping.values())
    for jname in sorted(list(unused_ja)):
        avail = sorted(nm for nm, iid in name_to_id.items() if iid not in used_ids)
        pick = fuzzy_pick(jname, avail, FUZZY_MIN_RATIO)
        if pick:
            mapping[jname] = name_to_id[pick]
            used_ids.add(name_to_id[pick])
            unused_ja.discard(jname)

    # greedy leftovers (deterministic)
    GREEDY_MIN = 0.75
    pairs: list[tuple[float, str, str]] = []
    avail_names = [nm for nm, iid in name_to_id.items() if iid not in used_ids]
    for jname in unused_ja:
        jl = jname.lower()
        jn = normalize_name(jname)
        for nm in avail_names:
            ratio = SequenceMatcher(None, jl, nm.lower()).ratio()
            nn = normalize_name(nm)
            if jn and nn:
                ratio = max(ratio, SequenceMatcher(None, jn, nn).ratio())
                if jn.startswith(nn) or nn.startswith(jn):
                    ratio = max(ratio, 0.80)
            pairs.append((ratio, jname, nm))
    pairs.sort(key=lambda t: (-t[0], t[1], t[2]))
    for ratio, jname, nm in pairs:
        if ratio < GREEDY_MIN:
            break
        iid = name_to_id[nm]
        if jname not in unused_ja or iid in used_ids:
            continue
        mapping[jname] = iid
        used_ids.add(iid)
        unused_ja.discard(jname)

    return mapping, sorted(unused_ja)


# ---------------------------------------------------------------------------
# Merge helpers
# ---------------------------------------------------------------------------

def merge_activities(our_acts: dict | None, ja_acts: dict | None) -> dict:
    our_acts = deepcopy(our_acts) if isinstance(our_acts, dict) else {}
    if not isinstance(ja_acts, dict):
        return our_acts
    for aid, aval in ja_acts.items():
        if aid not in our_acts:
            continue  # only IDs that exist on our side
        if not isinstance(aval, dict):
            continue
        slot = our_acts.setdefault(aid, {})
        if isinstance(aval.get("name"), str):
            slot["name"] = aval["name"]
        # preserve other our keys; overlay known
        for k, v in aval.items():
            if k == "name":
                continue
            slot[k] = deepcopy(v)
    return our_acts


def merge_effects(our_effects: dict | None, ja_effects: dict | None) -> dict:
    our_effects = deepcopy(our_effects) if isinstance(our_effects, dict) else {}
    if not isinstance(ja_effects, dict):
        return our_effects
    for eid, eval_ in ja_effects.items():
        if eid not in our_effects:
            continue
        if not isinstance(eval_, dict):
            continue
        slot = our_effects.setdefault(eid, {})
        for k in ("name", "description"):
            if isinstance(eval_.get(k), str):
                slot[k] = eval_[k]
    return our_effects


def merge_item_entry(our_item: dict, ja_item: dict) -> dict:
    out = deepcopy(our_item)
    if isinstance(ja_item.get("name"), str):
        out["name"] = ja_item["name"]
    if isinstance(ja_item.get("description"), str):
        out["description"] = ja_item["description"]
    if "activities" in out or "activities" in ja_item:
        out["activities"] = merge_activities(out.get("activities"), ja_item.get("activities"))
    if "effects" in out:
        out["effects"] = merge_effects(out.get("effects"), ja_item.get("effects"))
    elif "effects" not in out:
        out["effects"] = {}
    return out


def merge_page_entry(our_page: dict, ja_page: dict) -> dict:
    out = deepcopy(our_page)
    if isinstance(ja_page.get("name"), str):
        out["name"] = ja_page["name"]
    if isinstance(ja_page.get("text"), str):
        out["text"] = ja_page["text"]
    # preserve our `key` (English Babele key) when present
    return out


def merge_entry(
    pack: str,
    our: dict,
    ja: dict,
    nested_name_to_id: dict[str, str] | None = None,
    english_folder: str | None = None,
    english_key: str | None = None,
) -> dict:
    out = deepcopy(our)

    if isinstance(ja.get("name"), str):
        out["name"] = display_name_from_ja(english_key, ja["name"], pack=pack)
    elif english_key and pack in PACK_JA_NAME_OVERRIDES and english_key in PACK_JA_NAME_OVERRIDES[pack]:
        out["name"] = PACK_JA_NAME_OVERRIDES[pack][english_key]

    if pack == "actors24":
        if isinstance(ja.get("description"), str):
            out["biography"] = ja["description"]
        if isinstance(ja.get("tokenName"), str):
            out["tokenName"] = display_name_from_ja(english_key, ja["tokenName"], pack=pack)
        elif english_key and out.get("name") == PACK_JA_NAME_OVERRIDES.get(pack, {}).get(english_key):
            out["tokenName"] = out["name"]
        elif english_key and out.get("name") == english_key:
            # Keep token aligned when display name fell back to English
            if isinstance(out.get("tokenName"), str) and out["tokenName"] in BAD_JA_NAME_FOR_ENGLISH.get(
                english_key, set()
            ):
                out["tokenName"] = english_key
        # Force creature Tough token/name after merge
        if english_key == "Tough":
            creature = PACK_JA_NAME_OVERRIDES.get(pack, {}).get("Tough")
            if creature:
                out["name"] = creature
                out["tokenName"] = creature
        # items
        ja_items = ja.get("items")
        our_items = out.get("items") if isinstance(out.get("items"), dict) else {}
        if isinstance(ja_items, dict) and nested_name_to_id is not None:
            new_items = deepcopy(our_items)
            for jname, jitem in ja_items.items():
                iid = nested_name_to_id.get(jname)
                if not iid or iid not in our_items:
                    continue
                if isinstance(jitem, dict):
                    new_items[iid] = merge_item_entry(our_items[iid], jitem)
            out["items"] = new_items
        # keep effects
        out["effects"] = merge_effects(out.get("effects"), ja.get("effects"))
    elif pack == "content24":
        ja_pages = ja.get("pages")
        our_pages = out.get("pages") if isinstance(out.get("pages"), dict) else {}
        if isinstance(ja_pages, dict) and nested_name_to_id is not None:
            new_pages = deepcopy(our_pages)
            for jname, jpage in ja_pages.items():
                pid = nested_name_to_id.get(jname)
                if not pid or pid not in our_pages:
                    continue
                if isinstance(jpage, dict):
                    new_pages[pid] = merge_page_entry(our_pages[pid], jpage)
            out["pages"] = new_pages
    elif pack == "tables24":
        if isinstance(ja.get("description"), str):
            out["description"] = ja["description"]
        ja_results = ja.get("results")
        if isinstance(ja_results, dict):
            our_results = out.get("results") if isinstance(out.get("results"), dict) else {}
            new_results = deepcopy(our_results)
            for rk, rv in ja_results.items():
                if rk in our_results and isinstance(rv, str):
                    new_results[rk] = rv
            out["results"] = new_results
    else:
        # classes, origins, equipment, feats, spells
        if isinstance(ja.get("description"), str):
            out["description"] = ja["description"]
        if pack == "spells24" and isinstance(ja.get("materials"), str):
            out["materials"] = ja["materials"]
        if "activities" in out or isinstance(ja.get("activities"), dict):
            # ensure activities key exists if our had it
            if "activities" in out:
                out["activities"] = merge_activities(out.get("activities"), ja.get("activities"))
            elif isinstance(ja.get("activities"), dict):
                # only keep activities whose ids we... we have none; skip creating new
                pass
        if "effects" in out:
            out["effects"] = merge_effects(out.get("effects"), ja.get("effects"))
        if "advancement" in out and "advancement" not in ja:
            # keep as-is (empty)
            pass
        elif isinstance(ja.get("advancement"), dict) and "advancement" in out:
            # merge by id if present
            adv = deepcopy(out["advancement"])
            for aid, aval in ja["advancement"].items():
                if aid in adv and isinstance(aval, dict):
                    slot = adv.setdefault(aid, {})
                    for k, v in aval.items():
                        slot[k] = deepcopy(v)
            out["advancement"] = adv

    # entry.folder: always English original (never JA / placeholder / Spanish)
    if "folder" in out:
        if english_folder:
            out["folder"] = english_folder
        elif isinstance(out.get("folder"), str):
            # strip placeholder marker if present; do not keep translated labels
            folder = out["folder"]
            if folder.startswith(PLACEHOLDER_NAME_PREFIX):
                folder = folder[len(PLACEHOLDER_NAME_PREFIX) :]
            out["folder"] = folder

    return out


def strip_nested_document_blobs(entries: dict[str, Any]) -> int:
    """
    Remove accidental nested full documents under an entry (Spanish scaffold artifact).
    Example: entries.mmTough000000000.mmToughBoss00000
    """
    removed = 0
    for _oid, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        for key in list(entry.keys()):
            if key in ACTOR_ENTRY_FIELD_KEYS:
                continue
            val = entry[key]
            if not isinstance(val, dict):
                continue
            if "name" in val and ("items" in val or "biography" in val or "pages" in val):
                del entry[key]
                removed += 1
    return removed


def finalize_folder_ja(folder_ja: dict[str, str]) -> dict[str, str]:
    """Apply trusted overrides after merging upstream folder labels."""
    out = dict(folder_ja)
    for key, label in FOLDER_JA_OVERRIDES.items():
        if key in out:
            out[key] = label
    return out


def ensure_pack_mapping(data: dict, pack: str) -> None:
    """Ensure Babele mapping keys required for new fields."""
    if pack == "spells24":
        mapping = data.setdefault("mapping", {})
        if "materials" not in mapping:
            mapping["materials"] = "system.materials.value"
    # actors use converter; tokenName handled in actorFullById


def is_placeholder_entry(entry: dict) -> bool:
    name = entry.get("name")
    if isinstance(name, str) and name.startswith(PLACEHOLDER_NAME_PREFIX):
        return True
    for key in ("description", "biography", "text"):
        val = entry.get(key)
        if isinstance(val, str) and PLACEHOLDER_BODY in val:
            return True
    return False


# ---------------------------------------------------------------------------
# Pack processing
# ---------------------------------------------------------------------------

def load_merged_ja(srd_root: Path, relative_paths: list[str]) -> tuple[dict, list[str], dict[str, int]]:
    """
    Load and merge JA Babele JSON files (read-only).
    Later files overlay the same English entry key / folder key.
    Returns (merged_ja_doc, resolved_paths, per_file_entry_counts).
    """
    merged: dict[str, Any] = {"entries": {}, "folders": {}}
    resolved: list[str] = []
    per_file: dict[str, int] = {}
    for rel in relative_paths:
        path = (srd_root / rel).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(str(path))
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("entries") if isinstance(data.get("entries"), dict) else {}
        before = len(merged["entries"])
        for key, val in entries.items():
            merged["entries"][key] = val
        added = len(merged["entries"]) - before
        # count keys contributed (new or overlay)
        per_file[rel] = len(entries)
        if isinstance(data.get("folders"), dict):
            for fk, fv in data["folders"].items():
                if isinstance(fv, str):
                    merged["folders"][str(fk)] = fv
        label = data.get("label")
        if isinstance(label, str) and not label.startswith("dnd5e."):
            merged["label"] = label
        resolved.append(str(path))
        print(f"  ja-source {rel}: entries={len(entries)} (merged_total={len(merged['entries'])}, new_keys≈{added})")
    return merged, resolved, per_file


def process_pack(
    pack: str,
    our_path: Path,
    ja: dict,
    index: PackIndex,
) -> tuple[dict, dict, dict[str, str]]:
    our = json.loads(our_path.read_text(encoding="utf-8"))

    our_entries: dict = our.get("entries") or {}
    ja_entries: dict = ja.get("entries") or {}
    our_ids = sorted(our_entries.keys())

    stats = resolve_entries(our_ids, index.id_to_name, set(ja_entries.keys()))

    nested_stats = {
        "pages_mapped": 0,
        "pages_unmatched_ja": 0,
        "items_mapped": 0,
        "items_unmatched_ja": 0,
    }

    # Preserve original key order from our file
    new_entries: dict[str, Any] = {}
    for oid, our_entry in our_entries.items():
        english_folder = index.id_to_folder_name.get(oid)
        ja_key = stats.matched.get(oid)
        if not ja_key:
            entry = deepcopy(our_entry)
            if isinstance(entry, dict) and "folder" in entry and english_folder:
                entry["folder"] = english_folder
            new_entries[oid] = entry
            continue
        ja_entry = ja_entries[ja_key]
        nested_map: dict[str, str] | None = None

        if pack == "content24" and isinstance(ja_entry.get("pages"), dict):
            page_en = index.journal_pages.get(oid, {})
            nested_map, unused_pages = resolve_nested(
                page_en,
                ja_entry["pages"],
                set((our_entry.get("pages") or {}).keys()),
            )
            nested_stats["pages_mapped"] += len(nested_map)
            nested_stats["pages_unmatched_ja"] += len(unused_pages)

        if pack == "actors24" and isinstance(ja_entry.get("items"), dict):
            item_en = index.actor_items.get(oid, {})
            nested_map, unused_items = resolve_nested(
                item_en,
                ja_entry["items"],
                set((our_entry.get("items") or {}).keys()),
            )
            nested_stats["items_mapped"] += len(nested_map)
            nested_stats["items_unmatched_ja"] += len(unused_items)

        new_entries[oid] = merge_entry(
            pack,
            our_entry,
            ja_entry,
            nested_map,
            english_folder=english_folder,
            english_key=ja_key,
        )

    out = deepcopy(our)
    out["entries"] = new_entries
    nested_removed = strip_nested_document_blobs(out["entries"])

    # folders in Babele JSON: keep English labels (key -> same English string)
    our_folders = out.get("folders") if isinstance(out.get("folders"), dict) else {}
    if our_folders:
        out["folders"] = {str(k): str(k) for k in our_folders.keys()}

    # Separate JA folder table (not written into compendium folders)
    folder_ja: dict[str, str] = {str(k): "" for k in our_folders.keys()}
    if isinstance(ja.get("folders"), dict):
        for fk, fv in ja["folders"].items():
            if fk in folder_ja and isinstance(fv, str):
                folder_ja[fk] = fv
    folder_ja = finalize_folder_ja(folder_ja)

    # label: prefer JA label if Japanese-looking / non pack-id; else keep ours
    ja_label = ja.get("label")
    if isinstance(ja_label, str) and not ja_label.startswith("dnd5e."):
        out["label"] = ja_label

    ensure_pack_mapping(out, pack)

    report = {
        "pack": pack,
        "our_entries": len(our_entries),
        "ja_entries": len(ja_entries),
        "matched": len(stats.matched),
        "exact": stats.exact,
        "normalized": stats.normalized,
        "fuzzy": stats.fuzzy,
        "id_guess": stats.id_guess,
        "unmatched": stats.unmatched,
        "unmatched_ids": stats.unmatched_ids,
        "unused_ja_keys": stats.unused_ja_keys,
        "nested": nested_stats,
        "folder_ja_filled": sum(1 for v in folder_ja.values() if v),
        "folder_ja_total": len(folder_ja),
        "nested_blobs_removed": nested_removed,
        "still_placeholder_after_match": sorted(
            oid
            for oid, ja_key in stats.matched.items()
            if is_placeholder_entry(new_entries[oid])
        ),
    }
    return out, report, folder_ja


def dump_json(path: Path, data: dict) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")


def verify_outputs(repo: Path, reports: list[dict]) -> list[str]:
    """Return list of error strings; empty means OK."""
    errors: list[str] = []
    for rep in reports:
        pack = rep["pack"]
        path = repo / "compendium" / f"dnd5e.{pack}.json"
        if not path.exists():
            errors.append(f"missing output {path}")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("entries") or {}
        if len(entries) != rep["our_entries"]:
            errors.append(
                f"{pack}: entry count changed {rep['our_entries']} -> {len(entries)}"
            )
        # matched entries should not remain placeholders (name prefix)
        # Allow if JA itself used placeholder-like text (unlikely)
        for oid in rep.get("still_placeholder_after_match") or []:
            errors.append(f"{pack}:{oid} still placeholder after match")
        if pack == "spells24":
            mapping = data.get("mapping") or {}
            if mapping.get("materials") != "system.materials.value":
                errors.append(f"{pack}: materials mapping missing")
        folders = data.get("folders") or {}
        if isinstance(folders, dict):
            non_english = [k for k, v in folders.items() if v != k]
            if non_english:
                errors.append(f"{pack}: folders not English identity ({len(non_english)} keys)")
    return errors


# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------

def resolve_required_path(
    cli_value: Path | None,
    env_name: str,
    label: str,
) -> Path:
    """Resolve path from CLI flag or environment variable (CLI wins)."""
    if cli_value is not None:
        return cli_value.expanduser().resolve()
    env_raw = os.environ.get(env_name, "").strip()
    if env_raw:
        return Path(env_raw).expanduser().resolve()
    raise SystemExit(
        f"ERROR: {label} path required.\n"
        f"  Pass --{label.replace('_', '-')} PATH  or set {env_name}=PATH"
    )


def resolve_repo_path(cli_value: Path | None) -> Path:
    if cli_value is not None:
        return cli_value.expanduser().resolve()
    env_raw = os.environ.get(ENV_REPO, "").strip()
    if env_raw:
        return Path(env_raw).expanduser().resolve()
    return DEFAULT_REPO.resolve()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--repo",
        type=Path,
        default=None,
        help=f"Module repo root (default: script-relative, or ${ENV_REPO})",
    )
    ap.add_argument(
        "--srd2024",
        type=Path,
        default=None,
        help=f"srd2024 JSON directory (or ${ENV_SRD2024}). Required unless --verify-only.",
    )
    ap.add_argument(
        "--dnd5e-source",
        type=Path,
        default=None,
        help=f"dnd5e packs/_source directory (or ${ENV_DND5E_SOURCE}). Required unless --verify-only.",
    )
    ap.add_argument("--dry-run", action="store_true", help="Compute and report without writing outputs")
    ap.add_argument("--verify-only", action="store_true", help="Verify existing compendium / folder table")
    ap.add_argument("--report", type=Path, default=None, help="Report JSON path")
    ap.add_argument(
        "--folders-ja",
        type=Path,
        default=None,
        help="Output path for Japanese folder table (default: lang/folders-ja.json)",
    )
    args = ap.parse_args()

    repo = resolve_repo_path(args.repo)
    report_path = (args.report or (repo / "dev-tools" / "reports" / "apply_srd2024_ja_report.json")).resolve()
    folders_ja_path = (args.folders_ja or (repo / "lang" / "folders-ja.json")).resolve()

    print(f"SCRIPT_VERSION={SCRIPT_VERSION}")
    print(f"repo={repo}")

    if args.verify_only:
        errors: list[str] = []
        for pack in list(PACK_SOURCES) + list(SKIP_PACKS):
            path = repo / "compendium" / f"dnd5e.{pack}.json"
            if not path.exists():
                errors.append(f"missing {path}")
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if pack == "spells24":
                if (data.get("mapping") or {}).get("materials") != "system.materials.value":
                    errors.append("spells24 materials mapping missing")
            folders = data.get("folders") or {}
            if isinstance(folders, dict) and folders:
                non_english = [k for k, v in folders.items() if v != k]
                if non_english:
                    errors.append(f"{pack}: folders not English identity ({len(non_english)})")
            if pack in SKIP_PACKS:
                continue
            names = [e.get("name", "") for e in data["entries"].values()]
            translated = sum(
                1 for n in names if isinstance(n, str) and not n.startswith(PLACEHOLDER_NAME_PREFIX)
            )
            print(f"verify {pack}: translated_names={translated}/{len(names)}")
            if translated == 0:
                errors.append(f"{pack}: no translated names found")
        if folders_ja_path.exists():
            folder_table = json.loads(folders_ja_path.read_text(encoding="utf-8"))
            print(f"verify folders-ja packs={len(folder_table)}")
        else:
            errors.append(f"missing folders table: {folders_ja_path}")
        if errors:
            print("VERIFY FAIL:", *errors, sep="\n  ")
            return 1
        print("VERIFY OK")
        return 0

    try:
        srd = resolve_required_path(args.srd2024, ENV_SRD2024, "srd2024")
        dnd = resolve_required_path(args.dnd5e_source, ENV_DND5E_SOURCE, "dnd5e-source")
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2

    # Safety: never write under srd2024 or dnd5e
    for forbidden in (srd, dnd):
        if str(repo).startswith(str(forbidden)):
            print("ERROR: repo path is inside a read-only source tree", file=sys.stderr)
            return 2

    if not srd.is_dir():
        print(f"ERROR: srd2024 not found: {srd}", file=sys.stderr)
        return 2
    if not dnd.is_dir():
        print(f"ERROR: dnd5e source not found: {dnd}", file=sys.stderr)
        return 2

    print(f"srd2024={srd} (read-only)")
    print(f"dnd5e_source={dnd} (read-only)")

    reports: list[dict] = []
    outputs: dict[str, dict] = {}
    folders_ja_table: dict[str, dict[str, str]] = {}

    for pack, ja_rels in PACK_SOURCES.items():
        our_path = repo / "compendium" / f"dnd5e.{pack}.json"
        if not our_path.exists():
            print(f"ERROR: missing {our_path}", file=sys.stderr)
            return 2

        print(f"\n=== {pack} ===")
        try:
            ja, ja_paths, ja_per_file = load_merged_ja(srd, ja_rels)
        except FileNotFoundError as e:
            print(f"ERROR: missing JA source: {e}", file=sys.stderr)
            return 2

        index = build_pack_index(dnd, pack)
        print(
            f"  yaml ids={len(index.id_to_name)} "
            f"journals_with_pages={len(index.journal_pages)} "
            f"actors_with_items={len(index.actor_items)}"
        )
        out, rep, folder_ja = process_pack(pack, our_path, ja, index)
        rep["ja_sources"] = ja_rels
        rep["ja_source_paths"] = ja_paths
        rep["ja_source_entry_counts"] = ja_per_file
        outputs[pack] = out
        reports.append(rep)
        folders_ja_table[f"dnd5e.{pack}"] = folder_ja
        print(
            f"  matched={rep['matched']}/{rep['our_entries']} "
            f"(exact={rep['exact']} norm={rep['normalized']} fuzzy={rep['fuzzy']} id_guess={rep['id_guess']}) "
            f"unmatched={rep['unmatched']} unused_ja={len(rep['unused_ja_keys'])} "
            f"folders_ja={rep['folder_ja_filled']}/{rep['folder_ja_total']}"
        )
        if rep["nested"]["pages_mapped"] or rep["nested"]["items_mapped"]:
            print(f"  nested={rep['nested']}")

    # Include skipped packs' English folder keys with empty JA values
    for pack in SKIP_PACKS:
        our_path = repo / "compendium" / f"dnd5e.{pack}.json"
        if not our_path.exists():
            continue
        data = json.loads(our_path.read_text(encoding="utf-8"))
        folders = data.get("folders") if isinstance(data.get("folders"), dict) else {}
        # Normalize skipped pack folders to English identity as well when writing
        if folders and not args.dry_run:
            data["folders"] = {str(k): str(k) for k in folders.keys()}
            outputs[pack] = data
        folders_ja_table[f"dnd5e.{pack}"] = {str(k): "" for k in folders.keys()}

    skip_report = {
        "skipped_packs": list(SKIP_PACKS),
        "reason": "No corresponding JSON in srd2024; placeholders retained",
    }

    full_report = {
        "script_version": SCRIPT_VERSION,
        "fuzzy_min_ratio": FUZZY_MIN_RATIO,
        "id_guess_min_ratio": ID_GUESS_MIN_RATIO,
        "srd2024": str(srd),
        "dnd5e_source": str(dnd),
        "folders_ja_path": str(folders_ja_path),
        "packs": reports,
        "skipped": skip_report,
    }

    # Write report always (even dry-run) under repo
    report_path.parent.mkdir(parents=True, exist_ok=True)
    dump_json(report_path, full_report)
    print(f"\nreport -> {report_path}")

    # Sort folder table keys for determinism
    folders_ja_sorted = {
        pack: {k: folders_ja_table[pack][k] for k in sorted(folders_ja_table[pack])}
        for pack in sorted(folders_ja_table)
    }

    if args.dry_run:
        print("dry-run: compendium / folders-ja not written")
        print(f"folders-ja would write -> {folders_ja_path}")
        return 0

    for pack, data in outputs.items():
        out_path = repo / "compendium" / f"dnd5e.{pack}.json"
        if not str(out_path.resolve()).startswith(str(repo)):
            print(f"ERROR: refusing to write outside repo: {out_path}", file=sys.stderr)
            return 2
        dump_json(out_path, data)
        print(f"wrote {out_path.relative_to(repo)}")

    if not str(folders_ja_path.resolve()).startswith(str(repo)):
        print(f"ERROR: refusing to write folders-ja outside repo: {folders_ja_path}", file=sys.stderr)
        return 2
    folders_ja_path.parent.mkdir(parents=True, exist_ok=True)
    dump_json(folders_ja_path, folders_ja_sorted)
    print(f"wrote {folders_ja_path.relative_to(repo)}")

    # Post-write verification
    errors = verify_outputs(repo, reports)
    hard = [e for e in errors if "still placeholder" not in e]
    warn = [e for e in errors if "still placeholder" in e]
    if warn:
        print("WARNINGS:")
        for w in warn[:20]:
            print(" ", w)
        if len(warn) > 20:
            print(f"  ... +{len(warn)-20} more")
    if hard:
        print("VERIFY FAIL:", *hard, sep="\n  ")
        return 1

    spells = outputs["spells24"]["entries"]
    sample = spells.get("phbEvilAndGoodPr") or {}
    print("\nspot-check spells phbEvilAndGoodPr.name =", sample.get("name"))
    print("spot-check materials present =", "materials" in sample)
    print(
        "spot-check folders English (content Appendices) =",
        (outputs["content24"].get("folders") or {}).get("Appendices"),
    )
    print(
        "spot-check folders-ja content Appendices =",
        folders_ja_sorted.get("dnd5e.content24", {}).get("Appendices"),
    )

    print("\nDONE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
