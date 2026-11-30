# blueprint

プロジェクトの構想（目的・仮説・設計・整合条件・評価基準）を .ledger/ に記録し，議論して固め，実装と照合する工程スキル群．

## 導入

手順はマーケットプレイスの README（リポジトリ最上位の README.md）が定める．

- **対応先**：Claude Code 専用．構想を ledger の記録（`.ledger/`）に置き，ledger が Claude Code 専用なので，Claude には追加できないようにしてある．
- **依存先**：heal・ledger

## 使い方

構想は次の順に進める．

1. /blueprint:draft-blueprint で構想を把握し，記録する．
2. /blueprint:discuss-blueprint で方針を固める．
3. /blueprint:verify-code で実装との整合を走査する．

構想は，題が「目的：」「仮説：」「設計：」「整合条件：」「評価基準：」で始まる `.ledger/` の項として残る．書かれるのは，ledger の案として示され，承認された項だけである．構想の形は [BLUEPRINT.md](BLUEPRINT.md) が定める．

前身のプラグイン（groundwork）が作った `.claude/context.md` があれば，/blueprint:draft-blueprint がその中身を `.ledger/` へ移す案を示す．
