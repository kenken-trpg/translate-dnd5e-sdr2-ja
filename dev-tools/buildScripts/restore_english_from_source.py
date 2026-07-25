#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
restore_english_from_source.py — Replace leftover placeholders with original English
looked up by Foundry _id / English keys from source repos (never reverse-translate).

Targets:
  ［仮］…  and  ［日本語プレースホルダー］  (and HTML containing the latter)

Sources (read-only):
  --dnd5e-source / DND5E_SOURCE_DIR     required (dnd5e/packs/_source)
  --srd2024 / SRD2024_DIR               optional English-keyed Babele JSON
  --english-keys-json                   optional extra English-keyed JSON file(s)
  --es-compendium                       optional Spanish babel (fingerprint only)

Writes:
  compendium/dnd5e.*.json
  dev-tools/reports/restore_english_from_source_report.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SCRIPT_VERSION = "1.1.0"
DEFAULT_REPO = Path(__file__).resolve().parents[2]
ENV_DND5E_SOURCE = "DND5E_SOURCE_DIR"
ENV_SRD2024 = "SRD2024_DIR"
ENV_ES_COMPENDIUM = "ES_COMPENDIUM_DIR"
ENV_REPO = "TRANSLATE_DND5E_JA_REPO"

PLACEHOLDER_PREFIX = "［仮］"
PLACEHOLDER_BODY = "［日本語プレースホルダー］"

GENERIC_EFFECT_IDS = {"dnd5espellchange"}
GENERIC_EFFECT_NAMES = {"Spell Changes", "Cambios de Conjuros"}

UUID_ITEM_RE = re.compile(
    r"@UUID\[Compendium\.[^\]]+?\.(?:Item|Actor)\.([A-Za-z0-9]+)(?:\.[^\]]+)?\]"
)
NUM_RE = re.compile(r"\d+")


def resolve_repo(cli: Path | None) -> Path:
    if cli is not None:
        return cli.expanduser().resolve()
    raw = os.environ.get(ENV_REPO, "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return DEFAULT_REPO.resolve()


def resolve_required(cli: Path | None, env_name: str, flag: str) -> Path:
    if cli is not None:
        return cli.expanduser().resolve()
    raw = os.environ.get(env_name, "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    raise SystemExit(f"ERROR: --{flag} or env {env_name} required")


def resolve_optional(cli: Path | None, env_name: str) -> Path | None:
    if cli is not None:
        return cli.expanduser().resolve()
    raw = os.environ.get(env_name, "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return None


def needs_restore(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return (
        value.startswith(PLACEHOLDER_PREFIX)
        or PLACEHOLDER_BODY in value
        or value == PLACEHOLDER_BODY
    )


def dump_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def looks_english_label(s: str) -> bool:
    if not s or any("\u3040" <= ch <= "\u30ff" or "\u4e00" <= ch <= "\u9fff" for ch in s):
        return False
    if s.startswith(PLACEHOLDER_PREFIX) or PLACEHOLDER_BODY in s:
        return False
    return any(("A" <= ch <= "Z") or ("a" <= ch <= "z") for ch in s)


def name_alnum(n: str) -> str:
    return "".join(c for c in n if c.isalnum()).lower()


def id_core(fid: str) -> str:
    s = str(fid)
    if s.startswith("mm"):
        s = s[2:]
    return s.rstrip("0").lower()


def id_matches_english_name(fid: str, ename: str) -> bool:
    c = id_core(fid)
    if len(c) < 4:
        return False
    a = name_alnum(ename)
    if not a:
        return False
    return a.startswith(c) or c.startswith(a)


def find_english_by_id(fid: str, candidates: list[str]) -> str | None:
    hits = [e for e in candidates if id_matches_english_name(fid, e)]
    if not hits:
        return None
    if len(hits) == 1:
        return hits[0]
    hits.sort(key=lambda e: len(name_alnum(e)), reverse=True)
    # unique longest alnum wins when clearly longer
    if len(name_alnum(hits[0])) > len(name_alnum(hits[1])):
        return hits[0]
    return None


def extract_uuids(text: str) -> frozenset[str]:
    if not text:
        return frozenset()
    return frozenset(UUID_ITEM_RE.findall(text))


def extract_nums(text: str) -> frozenset[str]:
    if not text:
        return frozenset()
    return frozenset(NUM_RE.findall(text))


@dataclass
class EmbedInfo:
    item_id: str
    name: str
    effect_ids: frozenset[str]
    uuids: frozenset[str]


@dataclass
class EnglishIndex:
    """Map Foundry _id -> English field values from YAML source."""

    fields: dict[str, dict[str, Any]] = field(default_factory=dict)
    folder_names: dict[str, str] = field(default_factory=dict)
    effect_parent_name: dict[str, str] = field(default_factory=dict)
    actor_embeds: dict[str, list[EmbedInfo]] = field(default_factory=dict)
    # English document name -> description text (for fingerprint fallback)
    name_descriptions: dict[str, str] = field(default_factory=dict)

    def set(self, _id: str, key: str, value: Any) -> None:
        if _id is None or value is None:
            return
        _id = str(_id)
        if not isinstance(value, (str, int, float, bool)):
            return
        bucket = self.fields.setdefault(_id, {})
        if key in bucket:
            prev = bucket[key]
            if isinstance(prev, str) and prev.strip():
                return
        bucket[key] = value

    def get(self, _id: str, key: str) -> Any:
        return self.fields.get(str(_id), {}).get(key)


@dataclass
class EnglishKeyCatalog:
    """English-keyed Babele / JA packs (entry keys are English names)."""

    actor_names: list[str] = field(default_factory=list)
    actor_items: dict[str, list[str]] = field(default_factory=dict)
    journal_by_page_keys: dict[frozenset[str], str] = field(default_factory=dict)


def _as_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return None


def index_effects(idx: EnglishIndex, effects: Any, parent_name: str | None = None) -> None:
    if not isinstance(effects, list):
        return
    for eff in effects:
        if not isinstance(eff, dict):
            continue
        eid = eff.get("_id")
        if not eid:
            continue
        idx.set(eid, "name", _as_str(eff.get("name")))
        desc = eff.get("description")
        if isinstance(desc, dict):
            idx.set(eid, "description", _as_str(desc.get("value")))
        else:
            idx.set(eid, "description", _as_str(desc))
        if parent_name and looks_english_label(parent_name):
            idx.effect_parent_name.setdefault(str(eid), parent_name)


def index_activities(idx: EnglishIndex, activities: Any) -> None:
    if not isinstance(activities, dict):
        return
    for aid, act in activities.items():
        if not isinstance(act, dict):
            continue
        name = act.get("name")
        if name is None:
            name = ""
        if isinstance(name, str):
            idx.set(str(aid), "name", name)
        nested_id = act.get("_id")
        if nested_id and nested_id != aid:
            idx.set(str(nested_id), "name", name if isinstance(name, str) else "")


def index_advancement(idx: EnglishIndex, advancement: Any) -> None:
    if isinstance(advancement, list):
        iterable = advancement
    elif isinstance(advancement, dict):
        iterable = list(advancement.values())
    else:
        return
    for adv in iterable:
        if not isinstance(adv, dict):
            continue
        aid = adv.get("_id")
        if not aid:
            continue
        title = adv.get("title")
        hint = adv.get("hint")
        idx.set(aid, "title", title if isinstance(title, str) else "")
        if isinstance(hint, str):
            idx.set(aid, "hint", hint)
        elif hint is None:
            idx.set(aid, "hint", "")


def index_page(idx: EnglishIndex, page: dict) -> None:
    pid = page.get("_id")
    if not pid:
        return
    idx.set(pid, "name", _as_str(page.get("name")))
    text = page.get("text")
    if isinstance(text, dict):
        idx.set(pid, "text", _as_str(text.get("content")))
    elif isinstance(text, str):
        idx.set(pid, "text", text)

    system = page.get("system") if isinstance(page.get("system"), dict) else {}
    sys_text = system.get("text")
    if isinstance(sys_text, dict):
        idx.set(pid, "systemText.content", _as_str(sys_text.get("content")))
        idx.set(pid, "systemText", _as_str(sys_text.get("content")))

    desc = system.get("description")
    if isinstance(desc, dict):
        for k, v in desc.items():
            if isinstance(v, str):
                idx.set(pid, f"description.{k}", v)
                if k == "value":
                    idx.set(pid, "description", v)
    elif isinstance(desc, str):
        idx.set(pid, "description", desc)
        idx.set(pid, "description.value", desc)

    for key in ("subclassHeader", "subclass"):
        if key in system and isinstance(system.get(key), str):
            idx.set(pid, key, system.get(key))
            if key == "subclass":
                idx.set(pid, "description.subclass", system.get(key))
            if key == "subclassHeader":
                idx.set(pid, "subclassHeader", system.get(key))


def _desc_value(system: dict) -> str:
    desc = system.get("description")
    if isinstance(desc, dict):
        return desc.get("value") or ""
    if isinstance(desc, str):
        return desc
    return ""


def index_item_like(idx: EnglishIndex, doc: dict, *, as_actor_embed_of: str | None = None) -> None:
    """Index Item / Feature / Spell / Monster feature / Actor documents."""
    _id = doc.get("_id")
    name = _as_str(doc.get("name"))
    if _id:
        idx.set(_id, "name", name)

    system = doc.get("system") if isinstance(doc.get("system"), dict) else {}
    desc = _desc_value(system)
    if _id:
        idx.set(_id, "description", desc if desc is not None else "")
    if name and looks_english_label(name) and desc:
        idx.name_descriptions.setdefault(name, desc)

    materials = system.get("materials")
    if _id:
        if isinstance(materials, dict):
            idx.set(_id, "materials", _as_str(materials.get("value")))
        elif isinstance(materials, str):
            idx.set(_id, "materials", materials)

    details = system.get("details") if isinstance(system.get("details"), dict) else {}
    bio = details.get("biography")
    if _id:
        if isinstance(bio, dict):
            idx.set(_id, "biography", _as_str(bio.get("value")))
        elif isinstance(bio, str):
            idx.set(_id, "biography", bio)

    index_activities(idx, system.get("activities"))
    index_advancement(idx, system.get("advancement"))
    index_effects(idx, doc.get("effects"), parent_name=name)

    folder = doc.get("folder")
    if _id and folder is not None:
        folder = str(folder)
        if folder in idx.folder_names:
            idx.set(_id, "folder", idx.folder_names[folder])
        else:
            idx.set(_id, "folder", folder)

    if as_actor_embed_of and _id and name:
        eids = frozenset(
            str(e.get("_id"))
            for e in (doc.get("effects") or [])
            if isinstance(e, dict) and e.get("_id")
        )
        idx.actor_embeds.setdefault(as_actor_embed_of, []).append(
            EmbedInfo(
                item_id=str(_id),
                name=name,
                effect_ids=eids,
                uuids=extract_uuids(desc),
            )
        )

    items = doc.get("items")
    if isinstance(items, list) and _id:
        for item in items:
            if isinstance(item, dict):
                index_item_like(idx, item, as_actor_embed_of=str(_id))

    pages = doc.get("pages")
    if isinstance(pages, list):
        for page in pages:
            if isinstance(page, dict):
                index_page(idx, page)


def build_index(source_root: Path) -> EnglishIndex:
    idx = EnglishIndex()
    for path in sorted(source_root.rglob("_folder.yml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and data.get("_id") and data.get("name"):
            idx.folder_names[str(data["_id"])] = str(data["name"])
            idx.set(str(data["_id"]), "name", str(data["name"]))

    files = [p for p in source_root.rglob("*.yml") if p.name != "_folder.yml"]
    for i, path in enumerate(sorted(files), 1):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            index_item_like(idx, data)
        if i % 500 == 0:
            print(f"  indexed {i}/{len(files)} yaml files...")
    print(
        f"  indexed {len(files)} yaml files, ids={len(idx.fields)}, "
        f"effect_parents={len(idx.effect_parent_name)}, actors_with_embeds={len(idx.actor_embeds)}"
    )
    return idx


def _load_entries_from_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("entries"), dict):
        return data["entries"]
    if isinstance(data, dict):
        return data
    return {}


def build_english_key_catalog(paths: list[Path]) -> EnglishKeyCatalog:
    cat = EnglishKeyCatalog()
    seen_files: set[Path] = set()
    files: list[Path] = []
    for p in paths:
        if p is None:
            continue
        p = p.expanduser().resolve()
        if not p.exists():
            print(f"  warn: english-keys path missing: {p}")
            continue
        if p.is_dir():
            files.extend(sorted(p.glob("*.json")))
        else:
            files.append(p)
    for path in files:
        if path in seen_files:
            continue
        seen_files.add(path)
        try:
            entries = _load_entries_from_json(path)
        except Exception as e:
            print(f"  warn: skip {path.name}: {e}")
            continue
        n_actors = 0
        n_journals = 0
        for key, entry in entries.items():
            if not isinstance(key, str) or not looks_english_label(key):
                continue
            if not isinstance(entry, dict):
                continue
            pages = entry.get("pages")
            if isinstance(pages, dict) and pages:
                page_keys = frozenset(str(k) for k in pages.keys() if looks_english_label(str(k)))
                if page_keys:
                    cat.journal_by_page_keys.setdefault(page_keys, key)
                    n_journals += 1
            items = entry.get("items")
            if isinstance(items, dict) and items:
                item_names = [str(k) for k in items.keys() if looks_english_label(str(k))]
                if item_names:
                    cat.actor_names.append(key)
                    cat.actor_items[key] = item_names
                    n_actors += 1
        print(f"  english-keys {path.name}: actors={n_actors} journals={n_journals}")
    # dedupe actor names preserving order
    cat.actor_names = list(dict.fromkeys(cat.actor_names))
    print(
        f"  english-keys total actors={len(cat.actor_names)} "
        f"journals={len(cat.journal_by_page_keys)}"
    )
    return cat


def load_es_item_descriptions(es_root: Path | None) -> dict[str, str]:
    """Map Foundry item _id -> Spanish description (fingerprint only)."""
    out: dict[str, str] = {}
    if es_root is None:
        return out
    files: list[Path] = []
    if es_root.is_file():
        files = [es_root]
    elif es_root.is_dir():
        files = sorted((es_root / "compendium").glob("dnd5e.*.json"))
        if not files:
            files = sorted(es_root.glob("dnd5e.*.json"))
    for path in files:
        try:
            entries = _load_entries_from_json(path)
        except Exception:
            continue
        for entry in entries.values():
            if not isinstance(entry, dict):
                continue
            items = entry.get("items")
            if not isinstance(items, dict):
                continue
            for iid, item in items.items():
                if isinstance(item, dict) and isinstance(item.get("description"), str):
                    if iid not in out:
                        out[str(iid)] = item["description"]
    print(f"  es fingerprints: {len(out)} item descriptions")
    return out


def strip_placeholder_keep_rest(text: str) -> str:
    s = text
    s = s.replace(f"<p>{PLACEHOLDER_BODY}</p>", "")
    s = s.replace(PLACEHOLDER_BODY, "")
    if s.startswith(PLACEHOLDER_PREFIX):
        s = s[len(PLACEHOLDER_PREFIX) :]
    return s.strip()


def restore_scalar(
    obj: dict,
    key: str,
    english: Any,
    stats: dict,
    path: str,
    *,
    allow_empty: bool = False,
    fallback_strip: bool = False,
) -> None:
    if key not in obj:
        return
    cur = obj.get(key)
    if not needs_restore(cur):
        return
    if english is None:
        if allow_empty:
            obj[key] = ""
            stats["restored"] += 1
            return
        if fallback_strip and isinstance(cur, str):
            obj[key] = strip_placeholder_keep_rest(cur)
            stats["restored"] += 1
            stats.setdefault("stripped_without_source", []).append(path)
            return
        stats["miss"].append({"path": path, "key": key, "current": str(cur)[:80]})
        return
    if not isinstance(english, str):
        stats["miss"].append({"path": path, "key": key, "reason": "non-string english"})
        return
    obj[key] = english
    stats["restored"] += 1


def restore_effect(eid: str, eff: dict, idx: EnglishIndex, stats: dict, path: str) -> None:
    en_name = idx.get(eid, "name")
    if en_name is None and isinstance(eid, str) and not needs_restore(eid):
        if looks_english_label(eid):
            en_name = eid
    restore_scalar(eff, "name", en_name, stats, f"{path}.name")
    en_desc = idx.get(eid, "description")
    restore_scalar(
        eff,
        "description",
        en_desc,
        stats,
        f"{path}.description",
        allow_empty=(eid in idx.fields),
        fallback_strip=True,
    )


def restore_activity(aid: str, act: dict, idx: EnglishIndex, stats: dict, path: str) -> None:
    restore_scalar(act, "name", idx.get(aid, "name"), stats, f"{path}.name", allow_empty=(aid in idx.fields))


def restore_advancement(aid: str, adv: dict, idx: EnglishIndex, stats: dict, path: str) -> None:
    if "title" in adv and needs_restore(adv.get("title")):
        en = idx.get(aid, "title")
        adv["title"] = "" if en is None else en
        stats["restored"] += 1
    if "hint" in adv and needs_restore(adv.get("hint")):
        en = idx.get(aid, "hint")
        adv["hint"] = "" if en is None else en
        stats["restored"] += 1


def restore_page(pid: str, page: dict, idx: EnglishIndex, stats: dict, path: str) -> None:
    en_name = idx.get(pid, "name")
    if en_name is None and isinstance(page.get("key"), str) and page["key"].strip():
        en_name = page["key"]
    restore_scalar(page, "name", en_name, stats, f"{path}.name")

    restore_scalar(
        page,
        "text",
        idx.get(pid, "text"),
        stats,
        f"{path}.text",
        allow_empty=(pid in idx.fields),
        fallback_strip=True,
    )
    restore_scalar(page, "subclassHeader", idx.get(pid, "subclassHeader"), stats, f"{path}.subclassHeader")

    sys_text = page.get("systemText")
    if isinstance(sys_text, dict):
        restore_scalar(
            sys_text,
            "content",
            idx.get(pid, "systemText.content"),
            stats,
            f"{path}.systemText.content",
            allow_empty=(pid in idx.fields),
            fallback_strip=True,
        )

    desc = page.get("description")
    if isinstance(desc, dict):
        for k, v in list(desc.items()):
            if not needs_restore(v):
                continue
            en = idx.get(pid, f"description.{k}")
            if en is None and k == "value":
                en = idx.get(pid, "description")
            if en is None and k == "subclass":
                en = idx.get(pid, "subclass")
            if en is None:
                if pid in idx.fields:
                    desc[k] = ""
                    stats["restored"] += 1
                else:
                    desc[k] = strip_placeholder_keep_rest(v) if isinstance(v, str) else v
                    stats["restored"] += 1
                    stats.setdefault("stripped_without_source", []).append(f"{path}.description.{k}")
                continue
            desc[k] = en
            stats["restored"] += 1


def _effect_ids(item: dict) -> frozenset[str]:
    effects = item.get("effects")
    if not isinstance(effects, dict):
        return frozenset()
    return frozenset(str(k) for k in effects.keys()) - GENERIC_EFFECT_IDS


def resolve_item_name(
    iid: str,
    item: dict,
    parent_eid: str | None,
    idx: EnglishIndex,
    catalog: EnglishKeyCatalog,
    used: set[str],
) -> str | None:
    direct = idx.get(iid, "name")
    if isinstance(direct, str) and direct.strip() and not needs_restore(direct):
        return direct

    effects = item.get("effects") if isinstance(item.get("effects"), dict) else {}
    for eid, eff in effects.items():
        if eid in GENERIC_EFFECT_IDS:
            continue
        ename = eff.get("name") if isinstance(eff, dict) else None
        if ename in GENERIC_EFFECT_NAMES:
            continue
        parent = idx.effect_parent_name.get(str(eid))
        if parent and parent not in used:
            return parent

    if parent_eid:
        embeds = idx.actor_embeds.get(parent_eid) or []
        eids = _effect_ids(item)
        if eids:
            for emb in embeds:
                if emb.name in used:
                    continue
                if emb.effect_ids == eids or (eids and eids <= emb.effect_ids):
                    return emb.name
        uuids = extract_uuids(item.get("description") or "")
        if uuids:
            hits = [emb for emb in embeds if emb.name not in used and (emb.uuids & uuids)]
            if len(hits) == 1:
                return hits[0].name
            # Prefer feature (no effects) when spell with same UUID already consumed
            no_eff = [h for h in hits if not h.effect_ids]
            if len(no_eff) == 1:
                return no_eff[0].name

        actor_en = find_english_by_id(parent_eid, catalog.actor_names)
        if actor_en:
            candidates = [n for n in catalog.actor_items.get(actor_en, []) if n not in used]
            hit = find_english_by_id(iid, candidates)
            if hit:
                return hit

    return None


def fingerprint_resolve(
    iid: str,
    item: dict,
    candidates: list[str],
    idx: EnglishIndex,
    es_descs: dict[str, str],
) -> str | None:
    if not candidates:
        return None
    desc = item.get("description") or ""
    if "Reference[poisoned]" in desc or "&amp;Reference[poisoned]" in desc:
        for c in candidates:
            if c == "Ray of Sickness":
                return c
    effects = item.get("effects") if isinstance(item.get("effects"), dict) else {}
    real_effects = {k: v for k, v in effects.items() if k not in GENERIC_EFFECT_IDS}
    if not real_effects and not (desc or "").strip():
        if "Component Pouch" in candidates:
            return "Component Pouch"

    es_desc = es_descs.get(iid, "")
    if es_desc and candidates:
        es_nums = extract_nums(es_desc)
        best_name = None
        best_score = 0
        for c in candidates:
            en_desc = idx.name_descriptions.get(c, "")
            score = len(es_nums & extract_nums(en_desc))
            if score > best_score:
                best_score = score
                best_name = c
        if best_name and best_score > 0:
            return best_name
    return None


def restore_embedded_items(
    parent_eid: str,
    items: dict,
    idx: EnglishIndex,
    catalog: EnglishKeyCatalog,
    es_descs: dict[str, str],
    stats: dict,
    path: str,
) -> None:
    actor_en = find_english_by_id(parent_eid, catalog.actor_names)
    catalog_items = list(catalog.actor_items.get(actor_en, [])) if actor_en else []

    used: set[str] = set()
    for iid, item in items.items():
        if not isinstance(item, dict):
            continue
        n = item.get("name")
        if isinstance(n, str) and not needs_restore(n) and looks_english_label(n):
            used.add(n)
            continue
        # mm* id already english-keyed in catalog
        hit = find_english_by_id(str(iid), catalog_items)
        if hit and isinstance(n, str) and not needs_restore(n):
            used.add(hit)

    # Pass 1: direct / effect / yaml embed / mm-id
    for iid, item in items.items():
        if not isinstance(item, dict) or not needs_restore(item.get("name")):
            continue
        en = resolve_item_name(str(iid), item, parent_eid, idx, catalog, used)
        if en:
            item["name"] = en
            used.add(en)
            stats["restored"] += 1

    # Pass 2: fingerprints + unique leftover under English-key actor
    available = set(catalog_items) - used
    pending = [
        (str(iid), item)
        for iid, item in items.items()
        if isinstance(item, dict) and needs_restore(item.get("name"))
    ]
    for iid, item in list(pending):
        en = fingerprint_resolve(iid, item, sorted(available), idx, es_descs)
        if en and en in available:
            item["name"] = en
            available.discard(en)
            used.add(en)
            stats["restored"] += 1

    pending = [
        (str(iid), item)
        for iid, item in items.items()
        if isinstance(item, dict) and needs_restore(item.get("name"))
    ]
    if len(pending) == 1 and len(available) == 1:
        _iid, item = pending[0]
        en = next(iter(available))
        item["name"] = en
        available.clear()
        used.add(en)
        stats["restored"] += 1

    # Nested fields (description / effects / …); names already handled
    for iid, item in items.items():
        if not isinstance(item, dict):
            continue
        name_now = item.get("name")
        if needs_restore(name_now):
            stats["miss"].append(
                {
                    "path": f"{path}.{iid}.name",
                    "key": "name",
                    "current": str(name_now)[:80],
                }
            )
        restore_entry(
            str(iid),
            item,
            idx,
            catalog,
            es_descs,
            stats,
            f"{path}.{iid}",
            parent_eid=None,
            skip_name=True,
        )


def restore_entry(
    eid: str,
    entry: dict,
    idx: EnglishIndex,
    catalog: EnglishKeyCatalog,
    es_descs: dict[str, str],
    stats: dict,
    path: str,
    *,
    parent_eid: str | None = None,
    skip_name: bool = False,
) -> None:
    in_index = eid in idx.fields
    if not skip_name:
        en_name = idx.get(eid, "name")
        if en_name is None and parent_eid is None:
            # Journal: match English-key catalog by page keys
            pages = entry.get("pages")
            if isinstance(pages, dict) and pages:
                page_keys = frozenset(
                    str(p.get("key"))
                    for p in pages.values()
                    if isinstance(p, dict) and isinstance(p.get("key"), str) and p["key"].strip()
                )
                if page_keys and page_keys in catalog.journal_by_page_keys:
                    en_name = catalog.journal_by_page_keys[page_keys]
                else:
                    # also try page map keys when they are English
                    alt = frozenset(str(k) for k in pages.keys() if looks_english_label(str(k)))
                    if alt and alt in catalog.journal_by_page_keys:
                        en_name = catalog.journal_by_page_keys[alt]
        if en_name is None and parent_eid is not None:
            en_name = resolve_item_name(eid, entry, parent_eid, idx, catalog, set())
        restore_scalar(entry, "name", en_name, stats, f"{path}.name")

    restore_scalar(
        entry,
        "description",
        idx.get(eid, "description"),
        stats,
        f"{path}.description",
        allow_empty=in_index,
        fallback_strip=True,
    )
    restore_scalar(
        entry,
        "biography",
        idx.get(eid, "biography"),
        stats,
        f"{path}.biography",
        allow_empty=in_index,
        fallback_strip=True,
    )
    restore_scalar(
        entry,
        "materials",
        idx.get(eid, "materials"),
        stats,
        f"{path}.materials",
        allow_empty=in_index,
    )
    restore_scalar(entry, "folder", idx.get(eid, "folder"), stats, f"{path}.folder")
    if needs_restore(entry.get("tokenName")):
        restore_scalar(entry, "tokenName", idx.get(eid, "name"), stats, f"{path}.tokenName")

    acts = entry.get("activities")
    if isinstance(acts, dict):
        for aid, act in acts.items():
            if isinstance(act, dict):
                restore_activity(str(aid), act, idx, stats, f"{path}.activities.{aid}")

    effects = entry.get("effects")
    if isinstance(effects, dict):
        for xid, eff in effects.items():
            if isinstance(eff, dict):
                restore_effect(str(xid), eff, idx, stats, f"{path}.effects.{xid}")

    adv = entry.get("advancement")
    if isinstance(adv, dict):
        for aid, a in adv.items():
            if isinstance(a, dict):
                restore_advancement(str(aid), a, idx, stats, f"{path}.advancement.{aid}")

    items = entry.get("items")
    if isinstance(items, dict):
        restore_embedded_items(eid, items, idx, catalog, es_descs, stats, f"{path}.items")

    pages = entry.get("pages")
    if isinstance(pages, dict):
        for pid, page in pages.items():
            if isinstance(page, dict):
                restore_page(str(pid), page, idx, stats, f"{path}.pages.{pid}")

    # Rare: Spanish scaffold nests full actor blobs under sibling keys (e.g. Tough → Tough Boss)
    known = {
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
    }
    for key, val in list(entry.items()):
        if key in known or not isinstance(val, dict):
            continue
        if "name" in val and ("items" in val or "biography" in val or "pages" in val):
            restore_entry(
                str(key),
                val,
                idx,
                catalog,
                es_descs,
                stats,
                f"{path}.{key}",
                parent_eid=None,
            )


def count_placeholders(data: dict) -> int:
    n = 0

    def walk(o: Any) -> None:
        nonlocal n
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and needs_restore(o):
            n += 1

    walk(data)
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, default=None)
    ap.add_argument("--dnd5e-source", type=Path, default=None)
    ap.add_argument("--srd2024", type=Path, default=None)
    ap.add_argument(
        "--english-keys-json",
        type=Path,
        nargs="*",
        default=None,
        help="Extra English-keyed JSON (e.g. Downloads JA packs)",
    )
    ap.add_argument(
        "--es-compendium",
        type=Path,
        default=None,
        help="Spanish babel file/dir for description fingerprint only",
    )
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()

    repo = resolve_repo(args.repo)
    report_path = (
        args.report or (repo / "dev-tools" / "reports" / "restore_english_from_source_report.json")
    ).resolve()

    print(f"SCRIPT_VERSION={SCRIPT_VERSION}")
    print(f"repo={repo}")

    if args.verify_only:
        total = 0
        for path in sorted((repo / "compendium").glob("dnd5e.*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            n = count_placeholders(data)
            total += n
            print(f"verify {path.name}: placeholders={n}")
        print(f"verify total placeholders={total}")
        print("VERIFY OK" if total == 0 else "VERIFY HAS REMAINING")
        return 0 if total == 0 else 1

    try:
        dnd = resolve_required(args.dnd5e_source, ENV_DND5E_SOURCE, "dnd5e-source")
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    if not dnd.is_dir():
        print(f"ERROR: not a directory: {dnd}", file=sys.stderr)
        return 2

    srd = resolve_optional(args.srd2024, ENV_SRD2024)
    es_path = resolve_optional(args.es_compendium, ENV_ES_COMPENDIUM)

    print(f"dnd5e_source={dnd} (read-only)")
    print("Building English index from YAML...")
    idx = build_index(dnd)

    key_paths: list[Path] = []
    if srd is not None:
        key_paths.append(srd)
        print(f"srd2024={srd} (english keys, read-only)")
    if args.english_keys_json:
        key_paths.extend(args.english_keys_json)
    print("Building English-key catalog...")
    catalog = build_english_key_catalog(key_paths)

    print("Loading optional ES fingerprints...")
    es_descs = load_es_item_descriptions(es_path)

    pack_reports = []
    outputs: dict[str, dict] = {}

    for path in sorted((repo / "compendium").glob("dnd5e.*.json")):
        pack = path.stem.replace("dnd5e.", "")
        data = json.loads(path.read_text(encoding="utf-8"))
        before = count_placeholders(data)
        out = deepcopy(data)
        stats: dict[str, Any] = {"pack": pack, "restored": 0, "miss": [], "before": before}
        entries = out.get("entries") or {}
        for eid, entry in entries.items():
            if isinstance(entry, dict):
                restore_entry(str(eid), entry, idx, catalog, es_descs, stats, f"entries.{eid}")
        if isinstance(out.get("folders"), dict):
            out["folders"] = {str(k): str(k) for k in out["folders"].keys()}
        after = count_placeholders(out)
        stats["after"] = after
        stats["miss_count"] = len(stats["miss"])
        stats["miss_sample"] = stats["miss"][:40]
        del stats["miss"]
        pack_reports.append(stats)
        outputs[pack] = out
        print(
            f"{pack}: before={before} restored={stats['restored']} after={after} miss={stats['miss_count']}"
        )

    report = {
        "script_version": SCRIPT_VERSION,
        "dnd5e_source": str(dnd),
        "srd2024": str(srd) if srd else None,
        "es_compendium": str(es_path) if es_path else None,
        "indexed_ids": len(idx.fields),
        "packs": pack_reports,
        "total_after": sum(p["after"] for p in pack_reports),
    }
    dump_json(report_path, report)
    print(f"report -> {report_path}")

    if args.dry_run:
        print("dry-run: not writing compendium")
        return 0

    for pack, data in outputs.items():
        out_path = repo / "compendium" / f"dnd5e.{pack}.json"
        dump_json(out_path, data)
        print(f"wrote {out_path.relative_to(repo)}")

    # spot checks
    if "spells24" in outputs:
        sp = outputs["spells24"]["entries"].get("phbEvilAndGoodPr") or {}
        print(
            "spot-check spell effect name=",
            (sp.get("effects") or {}).get("0WW6DMPuabIZh1Tv", {}).get("name"),
        )
    if "actors24" in outputs:
        q = outputs["actors24"]["entries"].get("QuillatheLv01000") or {}
        items = q.get("items") or {}
        print(
            "spot-check Quillathe Hunter's Mark=",
            (items.get("iCf450qECu1PRkAZ") or {}).get("name"),
        )
        print(
            "spot-check Quillathe Favored Enemy=",
            (items.get("o0bC09CnUpZ4wvDt") or {}).get("name"),
        )
        bog = (outputs["actors24"]["entries"].get("mmBullywugBogSag") or {}).get("items") or {}
        print("spot-check Bog Staff=", (bog.get("mmBogStaff000000") or {}).get("name"))
        print("spot-check Druidcraft=", (bog.get("cWhKNOkywJvbuWgF") or {}).get("name"))
    if "content24" in outputs:
        print(
            "spot-check mmMonsterManual1=",
            (outputs["content24"]["entries"].get("mmMonsterManual1") or {}).get("name"),
        )

    print("DONE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
