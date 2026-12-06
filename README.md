# claude-plugins

[![scan](https://github.com/tomoking2004/claude-plugins/actions/workflows/scan.yml/badge.svg)](.github/workflows/scan.yml)

Claude と Claude Code のプラグインのマーケットプレイス．全プラグインを一つの美の基準（美の6条．[plugins/refine/BEAUTY.md](plugins/refine/BEAUTY.md)）で貫く．

## なぜ

- **確定版＝不動点**：refine プラグインは，走査（決めた項目を全件確かめること）で見つかる欠陥がゼロになるまで成果物を磨いて確定する．目指す先は，再び適用しても変わらない形（不動点）である．このリポジトリ自身も，走査のうち機械で判定できる部分は，再実行可能な検査（[scripts/scan.py](scripts/scan.py)）でゼロを確かめる．
- **一つの基準が全媒体を貫く**：コード・文書・コミットが同じ美の6条で仕上がる．
- **知能を償却する**：一度見つけた判断を走査の規律（何を見て何を確かめるか）へ固めるので，日々の仕上げにトップ級の知能は要らない．
- **完璧が自己進化する**：基準そのものが磨かれ，良くなった分は以後の全ての成果物に効く．

## 仕組み

「完璧」は二層で保たれる．

- **実行**：スキル（Claude が従う手順の定義）は判断を走査の規律に還元する．だから一定の能力があればどのモデルでも，同じ走査で同じ確定版を目指せる．
- **進化**：走査の規律で捉えきれない観点が現れたら，heal プラグインのスキル（/heal:heal-skill）が規律そのものを直し，以後は全モデルがそれを継承する．

## プラグイン

プラグインは，[plugins/](plugins/) 直下のディレクトリに一つずつ入っている．役目・導入・使い方は，それぞれの README.md が述べる．

## 導入

対応先（Claude Code だけか，Claude でも使えるか）と依存先は，各プラグインの README.md の「導入」が示す．

### Claude Code

次を実行する．`<plugin>` は導入するプラグインの名前（`plugins/` 直下のディレクトリ名）に置き換える．依存先は併せて入る．

```text
/plugin marketplace add tomoking2004/claude-plugins
/plugin install <plugin>@tomoking2004
```

### Claude

Claude（claude.ai とデスクトップアプリのチャット・Cowork）では，有料プランで次の順に追加する．

1. Customize > Plugins > Add > Add marketplace に `tomoking2004/claude-plugins` を入れる．
2. 使うプラグインを追加する．Claude Code 専用のプラグインは追加できない．
3. 依存先も同じ手順で追加する．

追加したプラグインは，同じアカウントでサインインした Claude Code にも同期される．その Claude Code に同名のプラグインを `/plugin install` で導入して有効にしてあれば，導入した版が優先される．同期されたプラグインの依存先は，Claude でも追加しておくか，Claude Code で `/plugin install` して有効にしておく——Claude Code の[公式文書](https://code.claude.com/docs/en/plugin-dependencies)が，プラグインの作者にそう案内するよう求めている．

チャットでは，`/` のメニューからスキルを選ぶか，依頼を言葉で書く．チャットからは手元のファイルにも git リポジトリにも触れないので，対象は会話に添えて渡す．使える範囲はプラグインごとに異なり，各プラグインの README.md の「導入」が示す（Cowork での範囲は定めていない）．

## 開発

- [docs/conventions.md](docs/conventions.md)：守ること——構成・美の基準・Claude への対応．
- [docs/development.md](docs/development.md)：やること——手元での読み込み・不変条件の走査・リリース．

## ライセンス

[MIT](LICENSE)
