#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apply_glossary_jp.py — Apply official D&D5e (2014) JP glossary terms deterministically.

Scope (v1):
  - Fill placeholder entry names (［仮］…) when YAML English name has an exact glossary hit
  - Fill empty values in lang/folders-ja.json via exact English folder-key hit
  - Translate monsterfeatures24 entry names the same way (bodies stay unless already JP)
  - Optionally fill placeholder activity / effect names via exact glossary hit on current
    English remnant (after stripping ［仮］)

Does NOT:
  - Rewrite already-translated Japanese entry names from srd2024
  - Invent prose descriptions from the glossary
  - Modify the glossary source file

Paths (CLI wins over env):
  --glossary / DND_GLOSSARY_JP   required unless --verify-only
  --dnd5e-source / DND5E_SOURCE_DIR  required unless --verify-only
  --repo / TRANSLATE_DND5E_JA_REPO   optional

Duplicate English keys in glossary:
  Score by category priority (pack-aware) + source priority + earlier line number.
  Winner is recorded in the report for audit.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from copy import deepcopy
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

SCRIPT_VERSION = "1.0.0"

DEFAULT_REPO = Path(__file__).resolve().parents[2]
ENV_GLOSSARY = "DND_GLOSSARY_JP"
ENV_DND5E_SOURCE = "DND5E_SOURCE_DIR"
ENV_REPO = "TRANSLATE_DND5E_JA_REPO"

PLACEHOLDER_PREFIX = "［仮］"
PLACEHOLDER_BODY = "［日本語プレースホルダー］"

# Higher = preferred when resolving duplicate EN keys
CATEGORY_SCORE: dict[str, int] = {
    "ルール": 100,
    "特徴": 98,
    "クラス特徴": 96,
    "クリーチャー能力": 95,
    "呪文": 94,
    "魔法のアイテム": 92,
    "アイテム": 90,
    "種族": 88,
    "背景": 87,
    "特技": 86,
    "クリーチャー": 84,
    "ダメージ種別": 83,
    "状態": 82,
    "技能": 81,
    "道具": 80,
    "見出し": 60,
    "見出し／ルール": 70,
    "定型句": 55,
    "その他": 40,
    "組織": 35,
    "地名": 30,
    "題名": 25,
    "人名": 10,
    "神格": 20,
}

SOURCE_SCORE_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"\bPHB", re.I), 50),
    (re.compile(r"\bMM\b", re.I), 48),
    (re.compile(r"\bDMG", re.I), 46),
    (re.compile(r"\bSRD", re.I), 44),
    (re.compile(r"\bXGE", re.I), 30),
    (re.compile(r"\bVGM", re.I), 28),
    (re.compile(r"\bMTF", re.I), 28),
    (re.compile(r"\bSCAG", re.I), 20),
]

# Pack → preferred categories (bonus)
PACK_CATEGORY_BONUS: dict[str, dict[str, int]] = {
    "monsterfeatures24": {"特徴": 40, "クリーチャー能力": 40, "ルール": 10},
    "spells24": {"呪文": 40, "ルール": 10},
    "equipment24": {"アイテム": 40, "魔法のアイテム": 40, "道具": 20},
    "feats24": {"特技": 40, "クラス特徴": 20},
    "classes24": {"クラス特徴": 40, "ルール": 15, "見出し": 5},
    "origins24": {"種族": 40, "背景": 40, "ルール": 10},
    "actors24": {"クリーチャー": 40, "人名": 5},
    "tables24": {"見出し": 20, "ルール": 20},
    "content24": {"見出し": 30, "ルール": 30, "見出し／ルール": 30},
    "folders": {"見出し": 40, "ルール": 30, "見出し／ルール": 35},
}


@dataclass(frozen=True)
class GlossEntry:
    en: str
    jp: str
    category: str
    source: str
    line: int


@dataclass
class ChosenGloss:
    en: str
    jp: str
    category: str
    source: str
    line: int
    score: int
    alternatives: int


def resolve_required_path(cli: Path | None, env_name: str, flag: str) -> Path:
    if cli is not None:
        return cli.expanduser().resolve()
    raw = os.environ.get(env_name, "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    raise SystemExit(f"ERROR: {flag} path required (CLI --{flag} or env {env_name})")


def resolve_repo(cli: Path | None) -> Path:
    if cli is not None:
        return cli.expanduser().resolve()
    raw = os.environ.get(ENV_REPO, "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return DEFAULT_REPO.resolve()


def source_score(src: str) -> int:
    best = 0
    for pat, score in SOURCE_SCORE_PATTERNS:
        if pat.search(src or ""):
            best = max(best, score)
    return best


def category_score(cat: str, pack: str) -> int:
    base = CATEGORY_SCORE.get(cat, 15)
    # also try prefix before slash
    if cat not in CATEGORY_SCORE and "／" in cat:
        base = max(base, CATEGORY_SCORE.get(cat.split("／")[0], 15))
    bonus = PACK_CATEGORY_BONUS.get(pack, {}).get(cat, 0)
    if not bonus and "／" in cat:
        bonus = PACK_CATEGORY_BONUS.get(pack, {}).get(cat.split("／")[0], 0)
    return base + bonus


def score_entry(entry: GlossEntry, pack: str) -> int:
    # Earlier line slightly preferred when scores tie (subtract tiny amount via separate tie-break)
    return category_score(entry.category, pack) + source_score(entry.source)


def parse_glossary(path: Path) -> list[GlossEntry]:
    entries: list[GlossEntry] = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        en = parts[0].strip()
        jp = parts[1].strip()
        if not en or not jp:
            continue
        cat = parts[2].strip() if len(parts) > 2 else ""
        src = parts[3].strip() if len(parts) > 3 else ""
        entries.append(GlossEntry(en=en, jp=jp, category=cat, source=src, line=i))
    return entries


def build_lookup(entries: list[GlossEntry], pack: str) -> dict[str, ChosenGloss]:
    by_en: dict[str, list[GlossEntry]] = {}
    for e in entries:
        by_en.setdefault(e.en, []).append(e)

    out: dict[str, ChosenGloss] = {}
    for en, group in by_en.items():
        ranked = sorted(
            group,
            key=lambda g: (-score_entry(g, pack), g.line, g.jp, g.category, g.source),
        )
        best = ranked[0]
        out[en] = ChosenGloss(
            en=en,
            jp=best.jp,
            category=best.category,
            source=best.source,
            line=best.line,
            score=score_entry(best, pack),
            alternatives=len(group) - 1,
        )
    return out


def load_id_to_name(source_root: Path, pack: str) -> dict[str, str]:
    root = source_root / pack
    id_to_name: dict[str, str] = {}
    if not root.is_dir():
        return id_to_name
    try:
        import yaml  # local import; optional for nested actor items
    except ImportError:
        yaml = None  # type: ignore

    for path in sorted(root.rglob("*.yml")):
        if path.name == "_folder.yml":
            continue
        text = path.read_text(encoding="utf-8")
        name = None
        _id = None
        for line in text.splitlines():
            if line.startswith("name:") and name is None:
                name = line[len("name:") :].strip().strip("'\"")
            elif line.startswith("_id:") and _id is None:
                _id = line[len("_id:") :].strip().strip("'\"")
        if _id and name:
            id_to_name[_id] = name

        # Nested pages / actor items (needs PyYAML)
        if yaml is not None:
            try:
                data = yaml.safe_load(text)
            except Exception:
                data = None
            if isinstance(data, dict):
                if pack == "actors24":
                    items = data.get("items")
                    if isinstance(items, list):
                        for item in items:
                            if not isinstance(item, dict):
                                continue
                            iid = item.get("_id")
                            iname = item.get("name")
                            if iid and iname:
                                id_to_name[str(iid)] = str(iname)
                pages = data.get("pages")
                if isinstance(pages, list):
                    for page in pages:
                        if not isinstance(page, dict):
                            continue
                        pid = page.get("_id")
                        pname = page.get("name")
                        if pid and pname:
                            id_to_name[str(pid)] = str(pname)
    return id_to_name


def is_placeholder_name(name: Any) -> bool:
    return isinstance(name, str) and name.startswith(PLACEHOLDER_PREFIX)


def strip_placeholder(name: str) -> str:
    if name.startswith(PLACEHOLDER_PREFIX):
        return name[len(PLACEHOLDER_PREFIX) :]
    return name


def dump_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def apply_to_folders(
    folders_path: Path,
    gloss_entries: list[GlossEntry],
) -> tuple[dict, dict]:
    table = json.loads(folders_path.read_text(encoding="utf-8"))
    lookup = build_lookup(gloss_entries, "folders")
    stats = {
        "filled": 0,
        "already": 0,
        "miss": 0,
        "filled_keys": [],
        "miss_keys": [],
    }
    new_table: dict[str, dict[str, str]] = {}
    for pack in sorted(table):
        fmap = table[pack]
        new_map: dict[str, str] = {}
        for en in sorted(fmap):
            cur = fmap[en]
            if isinstance(cur, str) and cur.strip():
                new_map[en] = cur
                stats["already"] += 1
                continue
            hit = lookup.get(en)
            if hit:
                new_map[en] = hit.jp
                stats["filled"] += 1
                stats["filled_keys"].append({"pack": pack, "en": en, "jp": hit.jp, "line": hit.line})
            else:
                new_map[en] = cur if isinstance(cur, str) else ""
                stats["miss"] += 1
                stats["miss_keys"].append({"pack": pack, "en": en})
        new_table[pack] = new_map
    return new_table, stats


def apply_to_pack(
    pack: str,
    data: dict,
    id_to_name: dict[str, str],
    gloss_entries: list[GlossEntry],
) -> tuple[dict, dict]:
    lookup = build_lookup(gloss_entries, pack)
    stats = {
        "pack": pack,
        "entry_name_filled": 0,
        "entry_name_miss_placeholder": 0,
        "activity_name_filled": 0,
        "effect_name_filled": 0,
        "examples": [],
        "miss_placeholders": [],
    }
    out = deepcopy(data)
    entries = out.get("entries") or {}

    for eid, entry in entries.items():
        if not isinstance(entry, dict):
            continue

        # Entry name
        if is_placeholder_name(entry.get("name")):
            en = id_to_name.get(eid)
            hit = lookup.get(en) if en else None
            if hit:
                entry["name"] = hit.jp
                stats["entry_name_filled"] += 1
                if len(stats["examples"]) < 12:
                    stats["examples"].append(
                        {"id": eid, "en": en, "jp": hit.jp, "line": hit.line, "cat": hit.category}
                    )
            else:
                stats["entry_name_miss_placeholder"] += 1
                if len(stats["miss_placeholders"]) < 30:
                    stats["miss_placeholders"].append({"id": eid, "en": en})

        # Activities
        acts = entry.get("activities")
        if isinstance(acts, dict):
            for aid, act in acts.items():
                if not isinstance(act, dict):
                    continue
                if not is_placeholder_name(act.get("name")):
                    continue
                remnant = strip_placeholder(act["name"]).strip()
                # Prefer glossary on English remnant; also try common EN if remnant is Spanish leftover — skip fuzzy
                hit = lookup.get(remnant)
                if hit:
                    act["name"] = hit.jp
                    stats["activity_name_filled"] += 1

        # Effects
        effects = entry.get("effects")
        if isinstance(effects, dict):
            for xid, eff in effects.items():
                if not isinstance(eff, dict):
                    continue
                if not is_placeholder_name(eff.get("name")):
                    continue
                remnant = strip_placeholder(eff["name"]).strip()
                hit = lookup.get(remnant)
                if hit:
                    eff["name"] = hit.jp
                    stats["effect_name_filled"] += 1

        # Actor embedded items
        items = entry.get("items")
        if isinstance(items, dict):
            for iid, item in items.items():
                if not isinstance(item, dict):
                    continue
                if not is_placeholder_name(item.get("name")):
                    continue
                en = id_to_name.get(iid) or strip_placeholder(item["name"]).strip()
                hit = lookup.get(en)
                if hit:
                    item["name"] = hit.jp
                    stats["entry_name_filled"] += 1

        # Journal pages
        pages = entry.get("pages")
        if isinstance(pages, dict):
            for pid, page in pages.items():
                if not isinstance(page, dict):
                    continue
                if not is_placeholder_name(page.get("name")):
                    continue
                en = (
                    id_to_name.get(pid)
                    or (page.get("key") if isinstance(page.get("key"), str) else None)
                    or strip_placeholder(page["name"]).strip()
                )
                hit = lookup.get(en) if en else None
                if hit:
                    page["name"] = hit.jp
                    stats["entry_name_filled"] += 1

    out["entries"] = entries
    # folders stay English identity
    if isinstance(out.get("folders"), dict):
        out["folders"] = {str(k): str(k) for k in out["folders"].keys()}
    return out, stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, default=None)
    ap.add_argument("--glossary", type=Path, default=None, help=f"Glossary TSV (or ${ENV_GLOSSARY})")
    ap.add_argument("--dnd5e-source", type=Path, default=None, help=f"dnd5e packs/_source (or ${ENV_DND5E_SOURCE})")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()

    repo = resolve_repo(args.repo)
    report_path = (args.report or (repo / "dev-tools" / "reports" / "apply_glossary_jp_report.json")).resolve()
    folders_path = repo / "lang" / "folders-ja.json"
    lookup_out = repo / "lang" / "glossary-2014-jp.lookup.json"

    print(f"SCRIPT_VERSION={SCRIPT_VERSION}")
    print(f"repo={repo}")

    if args.verify_only:
        errors = []
        if not report_path.exists():
            errors.append(f"missing report {report_path}")
        else:
            rep = json.loads(report_path.read_text(encoding="utf-8"))
            print("report script_version=", rep.get("script_version"))
        if not folders_path.exists():
            errors.append("missing folders-ja.json")
        # Live counts from compendium (idempotent)
        total_ph = 0
        for path in sorted((repo / "compendium").glob("dnd5e.*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            ph = sum(
                1
                for e in data["entries"].values()
                if isinstance(e.get("name"), str) and e["name"].startswith(PLACEHOLDER_PREFIX)
            )
            total_ph += ph
            print(f"verify {path.name}: placeholder_names={ph}/{len(data['entries'])}")
        if folders_path.exists():
            fj = json.loads(folders_path.read_text(encoding="utf-8"))
            filled = sum(1 for m in fj.values() for v in m.values() if v)
            empty = sum(1 for m in fj.values() for v in m.values() if not v)
            print(f"verify folders-ja: filled={filled} empty={empty}")
        if lookup_out.exists():
            print(f"verify lookup exists: {lookup_out.name}")
        else:
            errors.append(f"missing lookup {lookup_out}")
        if errors:
            print("VERIFY FAIL:", *errors, sep="\n  ")
            return 1
        print("VERIFY OK")
        return 0

    try:
        glossary_path = resolve_required_path(args.glossary, ENV_GLOSSARY, "glossary")
        dnd = resolve_required_path(args.dnd5e_source, ENV_DND5E_SOURCE, "dnd5e-source")
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2

    if not glossary_path.is_file():
        print(f"ERROR: glossary not found: {glossary_path}", file=sys.stderr)
        return 2
    if not dnd.is_dir():
        print(f"ERROR: dnd5e source not found: {dnd}", file=sys.stderr)
        return 2

    # Never write glossary source
    if str(glossary_path).startswith(str(repo)):
        # allowed if user copied into repo; still we only read
        pass

    print(f"glossary={glossary_path} (read-only)")
    print(f"dnd5e_source={dnd} (read-only)")

    gloss_entries = parse_glossary(glossary_path)
    print(f"glossary rows={len(gloss_entries)} unique_en={len({g.en for g in gloss_entries})}")

    # Default (pack-neutral) lookup snapshot for audit
    default_lookup = build_lookup(gloss_entries, "folders")
    lookup_serializable = {
        en: {
            "jp": c.jp,
            "category": c.category,
            "source": c.source,
            "line": c.line,
            "score": c.score,
            "alternatives": c.alternatives,
        }
        for en, c in sorted(default_lookup.items(), key=lambda kv: kv[0].lower())
    }

    pack_stats: list[dict] = []
    outputs: dict[str, dict] = {}

    for path in sorted((repo / "compendium").glob("dnd5e.*.json")):
        pack = path.stem.replace("dnd5e.", "")
        data = json.loads(path.read_text(encoding="utf-8"))
        id_to_name = load_id_to_name(dnd, pack)
        out, stats = apply_to_pack(pack, data, id_to_name, gloss_entries)
        outputs[pack] = out
        pack_stats.append(stats)
        print(
            f"{pack}: name_filled={stats['entry_name_filled']} "
            f"name_miss_ph={stats['entry_name_miss_placeholder']} "
            f"act_filled={stats['activity_name_filled']} "
            f"eff_filled={stats['effect_name_filled']}"
        )

    folders_new, folder_stats = apply_to_folders(folders_path, gloss_entries)
    print(
        f"folders-ja: filled={folder_stats['filled']} already={folder_stats['already']} miss={folder_stats['miss']}"
    )

    report = {
        "script_version": SCRIPT_VERSION,
        "glossary": str(glossary_path),
        "dnd5e_source": str(dnd),
        "glossary_rows": len(gloss_entries),
        "unique_en": len({g.en for g in gloss_entries}),
        "packs": pack_stats,
        "folders": {
            "filled_this_run": folder_stats["filled"],
            "already": folder_stats["already"],
            "miss": folder_stats["miss"],
            "filled": folder_stats["filled"],  # alias
            "filled_keys": folder_stats["filled_keys"],
            "miss_keys": folder_stats["miss_keys"],
        },
        "remaining_placeholder_names": {},
    }

    # Snapshot remaining placeholders after in-memory apply (deterministic audit)
    for pack, data in outputs.items():
        report["remaining_placeholder_names"][pack] = sum(
            1
            for e in (data.get("entries") or {}).values()
            if isinstance(e.get("name"), str) and e["name"].startswith(PLACEHOLDER_PREFIX)
        )

    dump_json(report_path, report)
    print(f"report -> {report_path}")

    if args.dry_run:
        print("dry-run: outputs not written")
        return 0

    for pack, data in outputs.items():
        out_path = repo / "compendium" / f"dnd5e.{pack}.json"
        dump_json(out_path, data)
        print(f"wrote {out_path.relative_to(repo)}")

    dump_json(folders_path, folders_new)
    print(f"wrote {folders_path.relative_to(repo)}")

    dump_json(lookup_out, lookup_serializable)
    print(f"wrote {lookup_out.relative_to(repo)} (normalized lookup audit)")

    # Spot checks
    mf = outputs.get("monsterfeatures24", {}).get("entries", {})
    sample_id = "mmAberrantGround"
    if sample_id in mf:
        print(f"spot-check {sample_id}.name =", mf[sample_id].get("name"))
    print("spot-check folders Barbarian =", folders_new.get("dnd5e.classes24", {}).get("Barbarian"))
    print("DONE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
