# claude-plugins

[![scan](https://github.com/tomoking2004/claude-plugins/actions/workflows/scan.yml/badge.svg)](.github/workflows/scan.yml)

Claude と Claude Code との仕事を，確かで心地よいものにするプラグインのマーケットプレイス．

## プラグイン

プラグインは，[plugins/](plugins/) 直下のディレクトリに一つずつ入っている．各プラグインの README.md が，導入と使い方を述べる．

### 方針と記録

- [blueprint](plugins/blueprint/)：プロジェクトの方針を議論して固め，実装がそれに沿っているかを確かめる．
- [ledger](plugins/ledger/)：決めたことと確かめた事実を，ユーザーが承認した分だけ .ledger/ に記録して整え，会話の始まりに要る分を Claude へ渡す．

### 分担と引き継ぎ

- [crew](plugins/crew/)：大きな仕事を，エージェントへ任せる部分と Claude 自身に残す部分に分ける．
- [baton](plugins/baton/)：会話が長くなったら，新しいセッションへ移ることを勧め，そのまま貼れる引き継ぎ文を渡す．

### 制作と仕上げ

- [assignment](plugins/assignment/)：大学の課題を，出題文・採点基準に照らして過不足なく仕上げる．
- [refine](plugins/refine/)：美の基準に照らして，コードと文書を最も美しい確定版へ仕上げる．

### 公開と報告

- [capstone](plugins/capstone/)：プロジェクト全体を仕上げ，変更を意味単位のコミットに分け，版を定めて公開まで進める．
- [issue](plugins/issue/)：他人のソフトウェアの不具合に気づいて issue の材料を集め，下書きを整えて，承認の後に GitHub へ立てる．

### 実行と運用

- [ops](plugins/ops/)：長く走るプログラムの起動と監視，Remote Control の常駐，Claude Code の履歴の掃除を担う．

### スキルの作成と修正

- [forge](plugins/forge/)：スキルやプラグインを，同じ役目の既存のものと比べて設計し，毎回同じ作業をスクリプトへ移して軽くし，スキル一つなら設計から仕上げまで通す．
- [heal](plugins/heal/)：スキルの失敗の原因を診断し，定義を直すか，開発者へ送る issue の文面を書く．定義全体の重複と食い違いも解消する．

### キャラクター

- [fox](plugins/fox/)：Claude とその分身（サブエージェント）が働く様子を，ドット絵のキツネでパネルに映す．
- [finch](plugins/finch/)：Claude とその分身（サブエージェント）が働く様子を，ドット絵のキンカチョウでパネルに映す．
- [theater](plugins/theater/)：キャラクターのプラグインが絵を映すための土台．それらを導入すると併せて入り，単体では何も映らない．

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
