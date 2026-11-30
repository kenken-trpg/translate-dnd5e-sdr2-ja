# D&D 5e SRD 2024 – 日本語翻訳 (Babele)

![Foundry v14](https://img.shields.io/badge/Foundry-v14-green)
![dnd5e 6.0.0](https://img.shields.io/badge/dnd5e-6.0.0-blue)
![Babele Required](https://img.shields.io/badge/Babele-required-orange)

> [!IMPORTANT]
> **本モジュールの SRD 2024（`dnd5e.*24`）翻訳は [dnd5eja（日本語化（DnD5版））](https://github.com/BrotherSharper/dnd5eja) に統合済みです。**
> dnd5eja の 6.x 対応（dnd5e 6.1.1 / Foundry VTT 14.367 以降）で `*24` 辞典が同梱されました（[`compendium/SRD-2024-NOTICE.txt`](https://github.com/BrotherSharper/dnd5eja/blob/master/compendium/SRD-2024-NOTICE.txt) にクレジットがあります）。
>
> - 通常の利用では **dnd5eja を使ってください**。本モジュールのインストールは不要です。
> - **dnd5eja と本モジュールを同時に有効化しないでください。** `*24` の訳やパック名が二重に上書きされます。
> - 本リポジトリは dnd5e 6.0.0 時点の翻訳ソース・開発ツールの参照用として残しています。

### 本モジュールは Wizards of the Coast とは無関係です。
### 非 SRD コンテンツは含みません。

本モジュールは **Creative Commons Attribution 4.0 International (CC-BY 4.0)** で公開された素材の翻訳枠組みです。

Dungeons & Dragons SRD 5.2.1 © Wizards of the Coast LLC.

---

## 概要

Foundry VTT の **dnd5e** システム向け、公式 **D&D 5e SRD 5.2.x (2024 ルール準拠)** コンペンディアムの日本語翻訳モジュールです。

実装はスペイン語版 [translate-dnd5e-sdr2-es](https://github.com/foundryvtt-sinregistrar/translate-dnd5e-sdr2-es) を参考にした **Babele** 構成です。

> **注意:** SRD/PHB/DMG 由来の日本語を一括適用済み（`apply_srd2024_ja.py`）。Babele の `folders` は英語 identity のまま。`lang/folders-ja.json` は将来のフォルダ日本語表示用で、**現時点では module 未配線・UI には未反映**です。`@UUID[...]{…}` の非CJK カスタムラベルは apply 時に除去します。

### 英語維持の方針（固定）

- **monsterfeatures24**: 名称・本文とも **英語のまま**。SRD/PHB/DMG 側に相当 JA パックが無いため一括適用対象外。将来ソースができたら apply に追加（2014 用語集だけで本文を作らない）。
- **プレメイド英雄の biography / 所持品本文**: 表示名は日本語化済みでも、本文 blob は上流に無いので **英語のまま**。
- **Central / Left / Right Pouch**: PHB/DMG に対応キーが無いため **英語のまま**（パターン補完で無理に埋めない）。

詳細は `dev-tools/reports/unmatched_fillability.md`。

---

## 対象コンペンディアム

- Classes (`dnd5e.classes24`)
- Spells (`dnd5e.spells24`)
- Feats (`dnd5e.feats24`)
- Equipment (`dnd5e.equipment24`)
- Monster Features (`dnd5e.monsterfeatures24`) — 上記方針どおり英語のまま
- Actors (`dnd5e.actors24`)
- Origins (`dnd5e.origins24`)
- Tables (`dnd5e.tables24`)
- Rules / Journal (`dnd5e.content24`)

---

## 必要環境

- Foundry VTT v13+（**verified: 14.365**）
- dnd5e 5.2.1+（**verified: 6.0.0** / SRD 2024 `*24` packs）
- [Babele](https://gitlab.com/riccisi/foundryvtt-babele) 2.7.5+

---

## インストール（開発）

1. 本リポジトリを Foundry の `Data/modules/translate-dnd5e-sdr2-ja` へ **symlink**（コピーより推奨。編集が即反映される）

```bash
ln -sfn /path/to/translate-dnd5e-sdr2-ja \
  "$HOME/Library/Application Support/FoundryVTT/Data/modules/translate-dnd5e-sdr2-ja"
```

モジュール追加・差し替え後は Foundry を再起動してパッケージ一覧を再スキャンする。

2. モジュール一覧で有効化（**Babele** も有効）
3. Foundry の言語を **日本語 (ja)** に設定
4. Babele がコンペンディアムを差し替えることを確認

### 実機スモーク

1. 世界を開き、言語 `ja` + Babele + 本モジュールが有効
2. Compendium **Classes** から任意クラスを1つ開き、名前・特徴説明が日本語であること
3. **Spells** から任意呪文を1つ開き、名前・本文・materials が破綻していないこと
4. **Actors** からモンスター1体を開き、名前／埋め込み特徴が日本語であること（英雄 biography は英語維持で可）
5. コンソールに Babele / converter の Traceback が無いこと

ローカル実機（Foundry 14.365 / dnd5e 6.0.0）で上記を確認済み。

品質ゲート（CLI）:

```bash
.venv/bin/python dev-tools/buildScripts/apply_srd2024_ja.py --verify-only
```

プレースホルダー・`name`/`tokenName` の余分な空白・非CJK の `@UUID[...]{label}` が残っていると失敗します。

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
