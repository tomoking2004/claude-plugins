# forge

スキルやプラグインを，同じ役目の既存のものと比べて設計し，毎回同じ作業をスクリプトへ移して軽くし，スキル一つなら設計から仕上げまで通す．

## 導入

手順はマーケットプレイスの README（リポジトリ最上位の README.md）が定める．

- **対応先**：Claude Code と Claude．チャットでは，/forge:distill-skill の調査から試しの入力を書くまでを行える——実行評価は Claude Code で行う．/forge:script-skill は，実行の記録を読むので Claude Code だけで使える．/forge:forge-skill は，チャットでは設計の段の実行評価の前で止まる．
- **依存先**：heal・refine
- **併せて要るもの**：/forge:distill-skill には Anthropic 公式の skill-creator，/forge:script-skill には Python 3 が要り，/forge:forge-skill は段の中で両方を使う．skill-creator は実行評価の委譲先で，依存には宣言していない．無ければ次で導入する．

```text
/plugin install skill-creator@claude-plugins-official
```

## 使い方

スキルを一つ作るか鍛え直す仕事を丸ごと任せるときは /forge:forge-skill を使う．/forge:distill-skill での設計と実行評価，/forge:script-skill での軽量化，refine の /refine:refine-docs での文面の仕上げを順に通し，段ごとに関門を確かめてから次へ進む．関門は，設計の段なら，評価で素の Claude（スキル無し）にも比べる相手の既存のスキルにも負けず，素の Claude に1件以上勝つこと，仕上げの後なら，減った規則の全てに在処か外した理由があることなどである．費用の重い操作（既存のスキルを走らせる比較・description の最適化・軽量化と仕上げの前後の版の比較）は，回数を添えて問うてから走らせる．

新しいプラグインやその部品（スキル・フック・画面拡張）を作るときは，書き始める前に /forge:distill-skill を使う．/forge:distill-skill と名指さなくても発動する．類似の既存のものを調べて比べ，取捨を決めて起草し，スキルならそのあと実行評価を skill-creator へ委譲する．既にあるものを，外部の同じ役目のものと比べ直すときにも使う．

作ったスキル・フック・CLAUDE.md の手順を軽くしたいときは /forge:script-skill を使う．実行の記録（`~/.claude/projects/` の会話の記録）から，実行のたびに同じ形で繰り返される作業を測って見つけ，スクリプトへ移す．移す前と後の出力を突き合わせて同じことを確かめ，減ったトークンを記録から測る．判断の要る作業は Claude に残し，承認を挟む段は承認ごと残す．
