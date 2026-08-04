#!/usr/bin/env bash
# PC 側で実行するセッション引き継ぎスクリプト。
#
# ローカルの Claude Code セッションを Markdown に書き出し、
# 引き継ぎ用ブランチに commit & push する。
# push されたものはクラウド側の Claude Code から読める。
#
#   ./tools/handoff.sh              # "ODL" を含む直近セッションを書き出す
#   ./tools/handoff.sh 曲名          # 検索語を指定
#   ./tools/handoff.sh --latest      # 検索せず直近のセッション
#
# 環境変数:
#   BRANCH=<名前>   push 先ブランチ (既定: claude/odl-latest-song-session-aij05y)
#   NO_PUSH=1       commit だけして push しない

set -euo pipefail

BRANCH="${BRANCH:-claude/odl-latest-song-session-aij05y}"
SEARCH="${1:-ODL}"

repo_root="$(git rev-parse --show-toplevel)"
cd "$repo_root"

if [ "$SEARCH" = "--latest" ]; then
  selector=(--latest)
  slug="latest"
else
  selector=(--search "$SEARCH")
  slug="$(printf '%s' "$SEARCH" | tr -c '[:alnum:]._-' '-' | sed 's/-\{2,\}/-/g; s/^-//; s/-$//')"
fi

outfile="sessions/${slug:-session}-$(date -u +%Y%m%d-%H%M).md"

python3 tools/export_claude_session.py "${selector[@]}" --thinking -o "$outfile"

# 引き継ぎブランチに乗せる。未コミットの作業は保持したまま切り替える。
current_branch="$(git rev-parse --abbrev-ref HEAD)"
if [ "$current_branch" != "$BRANCH" ]; then
  git fetch origin "$BRANCH" 2>/dev/null || true
  if git show-ref --verify --quiet "refs/heads/$BRANCH"; then
    git checkout "$BRANCH"
  elif git show-ref --verify --quiet "refs/remotes/origin/$BRANCH"; then
    git checkout -b "$BRANCH" "origin/$BRANCH"
  else
    git checkout -b "$BRANCH"
  fi
fi

git add "$outfile"
if git diff --cached --quiet; then
  echo "変更なし。新しい内容がありませんでした。"
  exit 0
fi

git commit -m "Add Claude Code session export: $(basename "$outfile")"

if [ "${NO_PUSH:-}" = "1" ]; then
  echo "commit しました（push はスキップ）: $outfile"
  exit 0
fi

for delay in 2 4 8 16 0; do
  if git push -u origin "$BRANCH"; then
    echo
    echo "完了。クラウド側の Claude Code で次のように伝えてください:"
    echo "  「$outfile を読んで続きから作業して」"
    exit 0
  fi
  [ "$delay" = "0" ] && break
  echo "push に失敗。${delay}秒後に再試行します…" >&2
  sleep "$delay"
done

echo "push に失敗しました。ネットワークと認証を確認してください。" >&2
exit 1
