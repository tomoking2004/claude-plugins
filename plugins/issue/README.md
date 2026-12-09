# issue

issue の下書きを確かめて整え，承認の後に GitHub へ issue を立てるスキル．

## 導入

手順はマーケットプレイスの README（リポジトリ最上位の README.md）が定める．

- **対応先**：Claude Code 専用．issue を立てるのに GitHub CLI（`gh`）を使うので，Claude には追加できないようにしてある．`gh` を入れ，`gh auth login` を済ませておく．
- **依存先**：heal

## 使い方

- **issue を出す**：`/issue:file-issue <md のパス | 説明文>` が，送り先のリポジトリを確かめ，同じ事柄の issue を探し，題と本文を整えて全文を示す．承認すると issue を立て，番号と URL を返す．issue を立てるのは外へ出す操作なので，このスキルは名指したときだけ動き，頼み方から自動では発動しない．
- **スキルの失敗を報告する**：/heal:heal-skill が原因を診断して issue の文面を出したら，同じ会話で `/issue:file-issue` を何も添えずに打つと，その文面を送れる．
