# claude-plugins

[![scan](https://github.com/tomoking2004/claude-plugins/actions/workflows/scan.yml/badge.svg)](.github/workflows/scan.yml)

Claude と Claude Code との仕事を，確かで心地よいものにするプラグインのマーケットプレイス．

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
