# D&D 5e SRD 2024 – 日本語翻訳 (Babele)

![Foundry v13](https://img.shields.io/badge/Foundry-v13-green)
![dnd5e 5.2.x](https://img.shields.io/badge/dnd5e-5.2.x-blue)
![Babele Required](https://img.shields.io/badge/Babele-required-orange)

### 本モジュールは Wizards of the Coast とは無関係です。
### 非 SRD コンテンツは含みません。

本モジュールは **Creative Commons Attribution 4.0 International (CC-BY 4.0)** で公開された素材の翻訳枠組みです。

Dungeons & Dragons SRD 5.2.1 © Wizards of the Coast LLC.

---

## 概要

Foundry VTT の **dnd5e** システム向け、公式 **D&D 5e SRD 5.2.x (2024 ルール準拠)** コンペンディアムの日本語翻訳モジュールです。

実装はスペイン語版 [translate-dnd5e-sdr2-es](https://github.com/foundryvtt-sinregistrar/translate-dnd5e-sdr2-es) を参考にした **Babele** 構成です。

> **注意:** `monsterfeatures24` の名称は2014公式対訳表で一部補完済み（本文は未）。未ヒット条目・装備の一部区画などはプレースホルダーのまま。一括適用は `apply_srd2024_ja.py` / `apply_glossary_jp.py` を参照。Babele の `folders` は英語のまま、日本語フォルダ名は `lang/folders-ja.json`。

---

## 対象コンペンディアム

- Classes (`dnd5e.classes24`)
- Spells (`dnd5e.spells24`)
- Feats (`dnd5e.feats24`)
- Equipment (`dnd5e.equipment24`)
- Monster Features (`dnd5e.monsterfeatures24`)
- Actors (`dnd5e.actors24`)
- Origins (`dnd5e.origins24`)
- Tables (`dnd5e.tables24`)
- Rules / Journal (`dnd5e.content24`)

---

## 必要環境

- Foundry VTT v13+
- dnd5e SRD 5.2.x
- [Babele](https://gitlab.com/riccisi/foundryvtt-babele)

---

## インストール（開発）

1. 本リポジトリを Foundry の `Data/modules/translate-dnd5e-sdr2-ja` に配置
2. モジュール一覧で有効化
3. Foundry の言語を **日本語 (ja)** に設定
4. Babele がコンペンディアムを差し替えることを確認

---

## 構成

```
translate-dnd5e-sdr2-ja/
├── module.json
├── scripts/
│   ├── babele-register.js
│   ├── converters.js
│   └── converters/
├── compendium/
│   └── dnd5e.*.json
└── lang/
    ├── en.json
    └── ja.json
```

アーキテクチャ: **Mapping First → Converter Second**

---

## ライセンス / 謝辞

- 構造の参考: [translate-dnd5e-sdr2-es](https://github.com/foundryvtt-sinregistrar/translate-dnd5e-sdr2-es)
- SRD 素材: Wizards of the Coast (CC-BY 4.0)
