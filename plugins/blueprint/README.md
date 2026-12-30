# blueprint

プロジェクトの方針を議論して固め，実装がそれに沿っているかを確かめる．

## 導入

手順はマーケットプレイスの README（リポジトリ最上位の README.md）が定める．

- **対応先**：Claude Code 専用．方針を ledger の記録（`.ledger/`）に置き，ledger が Claude Code 専用なので，Claude には追加できないようにしてある．
- **依存先**：heal・ledger

## 使い方

- /blueprint:discuss-blueprint で，方針を議論して固める．方針がまだ無い新しいプロジェクトも，ここから始める．
- /blueprint:verify-code で，実装が方針に沿うかを走査し，沿わない所は承認を得て直す．方針がまだ無ければ，/blueprint:discuss-blueprint で決めるよう伝えて止まる．

方針は，`.ledger/` の項のうち，後の仕事を縛る決定として残る．決定の種類（目的・仮説・仕様など）は決めておらず，プロジェクトにある決定をそのまま扱う．書かれるのは，ledger の案として示され，承認された項だけである．方針の形と読み書きの決まりは [BLUEPRINT.md](BLUEPRINT.md) が定める．
