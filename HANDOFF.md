# PC のセッションをクラウド側に引き継ぐ

PC のターミナルで動かしている Claude Code の会話は、そのマシンのローカルファイル
（`~/.claude/projects/<作業ディレクトリのスラグ>/<session-id>.jsonl`）にしか残らない。
クラウド上の Claude Code（claude.ai/code / モバイルアプリ）は別マシンの隔離環境で動くので、
PC のセッションを直接開くことはできない。

そこで、セッションを Markdown に書き出して git に載せる。
push されたものはクラウド側から読めるので、そこから続きを再開できる。

## 手順（PC 側で実行）

```bash
# 1. このリポジトリを clone / pull しておく
git clone git@github.com:jplnkn/github.io.git
cd github.io
git fetch origin claude/odl-latest-song-session-aij05y
git checkout claude/odl-latest-song-session-aij05y

# 2. どのセッションがあるか確認
python3 tools/export_claude_session.py --list

# 3. 書き出して push（"ODL" を含む直近のセッションを拾う）
./tools/handoff.sh ODL
```

`handoff.sh` は `sessions/ODL-<日時>.md` を作り、引き継ぎブランチに commit して push する。

## そのあと（クラウド側で）

会話でこう伝えればいい:

> `sessions/ODL-20260804-0208.md` を読んで、続きから作業して

## 曲の素材そのものも渡す場合

会話ログだけでは足りないことが多い。歌詞・コード進行・構成メモなどのテキストは、
同じブランチに置いて一緒に push しておくと確実に読める。

```bash
mkdir -p songs/odl-latest
cp ~/path/to/歌詞.txt songs/odl-latest/
git add songs/ && git commit -m "Add ODL latest song materials" && git push
```

DAW のプロジェクトファイルや音源（`.logicx` / `.als` / `.wav` など）は
バイナリで巨大になりがちなので git には向かない。
Google Drive にアップロードしてもらえれば、そちら経由で読める
（このセッションは Drive コネクタが繋がっている）。

## コマンド詳細

```
python3 tools/export_claude_session.py --list             # セッション一覧
python3 tools/export_claude_session.py --search ODL       # 検索して標準出力
python3 tools/export_claude_session.py --latest -o out.md # 直近のものを書き出し
python3 tools/export_claude_session.py --session <ID> -o out.md
```

| オプション | 意味 |
| --- | --- |
| `--thinking` | 思考ブロックも含める（`handoff.sh` では既定で有効） |
| `--tool-results` | ツールの実行結果も含める（かなり長くなる） |
| `--no-tools` | ツール呼び出しを省いて会話だけにする |
| `--limit N` | ツール入出力を N 文字で切る（既定 800、`0` で無制限） |
| `--include-sidechains` | サブエージェントのやり取りも含める |

`handoff.sh` の環境変数:

| 変数 | 意味 |
| --- | --- |
| `BRANCH=<名前>` | push 先ブランチ（既定 `claude/odl-latest-song-session-aij05y`） |
| `NO_PUSH=1` | commit だけして push しない |

## 補足

- PC 側で元のセッションを再開するなら `claude --resume <session-id>`（`claude --resume` だけで選択画面）。
- クラウド側（claude.ai/code）で始めたセッションであれば、この手順は不要。
  claude.ai/code を開けば同じセッションがそのまま続けられる。
