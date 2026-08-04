#!/usr/bin/env python3
"""Claude Code のローカルセッション履歴を読みやすい Markdown に書き出す。

Claude Code は会話ログを ~/.claude/projects/<作業ディレクトリのスラグ>/<session-id>.jsonl
に保存する。このスクリプトはその JSONL を読んで Markdown に変換するので、
書き出したファイルを git に載せれば別のマシン（クラウド上の Claude Code など）から
同じ文脈を読める。

使い方:
    python3 tools/export_claude_session.py --list
    python3 tools/export_claude_session.py --search ODL -o sessions/odl.md
    python3 tools/export_claude_session.py --latest -o sessions/latest.md
    python3 tools/export_claude_session.py --session <session-id> -o out.md

標準ライブラリのみ。Python 3.8+。
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PROJECTS_DIR = Path.home() / ".claude" / "projects"

# 会話の内容ではない自動挿入テキスト。要約からは省く。
NOISE_PREFIXES = (
    "<system-reminder>",
    "<command-name>",
    "<local-command-stdout>",
    "Caveat: The messages below were generated",
)


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def fmt_time(dt):
    if dt is None:
        return "?"
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def load_session(path):
    """JSONL を読んでエントリのリストを返す。壊れた行は飛ばす。"""
    entries = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


def blocks_of(entry):
    """メッセージ本体を content ブロックのリストに正規化する。"""
    message = entry.get("message")
    if not isinstance(message, dict):
        return []
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def is_noise(text):
    stripped = text.lstrip()
    return any(stripped.startswith(prefix) for prefix in NOISE_PREFIXES)


def plain_text(entry):
    """エントリから人が読むテキストだけを取り出す。"""
    parts = []
    for block in blocks_of(entry):
        if block.get("type") == "text":
            text = block.get("text", "")
            if text and not is_noise(text):
                parts.append(text)
    return "\n".join(parts).strip()


def session_summary(path):
    """一覧表示用にセッションの概要を組み立てる。"""
    entries = load_session(path)
    first_prompt = ""
    cwd = ""
    branch = ""
    turns = 0
    first_time = None
    last_time = None

    for entry in entries:
        kind = entry.get("type")
        if kind not in ("user", "assistant"):
            continue
        if entry.get("isSidechain"):
            continue
        turns += 1
        stamp = parse_time(entry.get("timestamp"))
        if stamp:
            first_time = first_time or stamp
            last_time = stamp
        cwd = cwd or entry.get("cwd", "")
        branch = branch or entry.get("gitBranch", "")
        if kind == "user" and not first_prompt:
            first_prompt = plain_text(entry).replace("\n", " ")[:120]

    return {
        "path": path,
        "id": path.stem,
        "cwd": cwd,
        "branch": branch,
        "turns": turns,
        "first_prompt": first_prompt,
        "started": first_time,
        "updated": last_time or datetime.fromtimestamp(path.stat().st_mtime, timezone.utc),
    }


def find_sessions(projects_dir):
    if not projects_dir.is_dir():
        return []
    paths = sorted(projects_dir.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [session_summary(p) for p in paths]


def matches(summary, term):
    """セッション名・作業ディレクトリ・最初の発言、それでも駄目なら全文を検索。"""
    needle = term.lower()
    haystacks = (summary["id"], summary["cwd"], summary["branch"], summary["first_prompt"])
    if any(needle in (h or "").lower() for h in haystacks):
        return True
    try:
        with summary["path"].open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if needle in line.lower():
                    return True
    except OSError:
        pass
    return False


def truncate(text, limit):
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit] + "\n… （{} 文字省略）".format(len(text) - limit)


def render_tool_use(block, limit):
    name = block.get("name", "tool")
    payload = block.get("input", {})
    try:
        rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    except (TypeError, ValueError):
        rendered = str(payload)
    return "**🔧 {}**\n\n```json\n{}\n```".format(name, truncate(rendered, limit))


def render_tool_result(block, limit):
    payload = block.get("content")
    if isinstance(payload, list):
        chunks = [p.get("text", "") for p in payload if isinstance(p, dict) and p.get("type") == "text"]
        rendered = "\n".join(chunks)
    else:
        rendered = payload if isinstance(payload, str) else str(payload)
    rendered = rendered.strip()
    if not rendered:
        return ""
    return "<details><summary>ツール結果</summary>\n\n```\n{}\n```\n\n</details>".format(
        truncate(rendered, limit)
    )


def render(entries, options):
    lines = []
    for entry in entries:
        kind = entry.get("type")
        if kind not in ("user", "assistant"):
            continue
        if entry.get("isSidechain") and not options.include_sidechains:
            continue

        stamp = fmt_time(parse_time(entry.get("timestamp")))
        chunks = []
        for block in blocks_of(entry):
            btype = block.get("type")
            if btype == "text":
                text = block.get("text", "")
                if text and not is_noise(text):
                    chunks.append(text.strip())
            elif btype == "thinking" and options.thinking:
                thought = block.get("thinking", "").strip()
                if thought:
                    chunks.append(
                        "<details><summary>思考</summary>\n\n{}\n\n</details>".format(
                            truncate(thought, options.limit)
                        )
                    )
            elif btype == "tool_use" and options.tools:
                chunks.append(render_tool_use(block, options.limit))
            elif btype == "tool_result" and options.tool_results:
                rendered = render_tool_result(block, options.limit)
                if rendered:
                    chunks.append(rendered)

        body = "\n\n".join(c for c in chunks if c).strip()
        if not body:
            continue

        speaker = "👤 ユーザー" if kind == "user" else "🤖 Claude"
        lines.append("## {}  <sub>{}</sub>\n\n{}\n".format(speaker, stamp, body))

    return "\n---\n\n".join(lines)


def build_document(summary, entries, options):
    header = [
        "# Claude Code セッション記録",
        "",
        "| 項目 | 値 |",
        "| --- | --- |",
        "| セッション ID | `{}` |".format(summary["id"]),
        "| 作業ディレクトリ | `{}` |".format(summary["cwd"] or "?"),
        "| git ブランチ | `{}` |".format(summary["branch"] or "?"),
        "| 開始 | {} |".format(fmt_time(summary["started"])),
        "| 最終更新 | {} |".format(fmt_time(summary["updated"])),
        "| やり取り数 | {} |".format(summary["turns"]),
        "",
        "> PC 上のローカルセッションから書き出したもの。"
        " PC で続きを再開するには `claude --resume {}`。".format(summary["id"]),
        "",
        "---",
        "",
        "",
    ]
    return "\n".join(header) + render(entries, options) + "\n"


def cmd_list(sessions):
    if not sessions:
        print("セッションが見つかりません。")
        return 1
    print("{:<38} {:>5}  {:<17}  {}".format("SESSION ID", "TURNS", "UPDATED", "作業ディレクトリ / 冒頭"))
    for summary in sessions:
        print(
            "{:<38} {:>5}  {:<17}  {}".format(
                summary["id"],
                summary["turns"],
                fmt_time(summary["updated"]).replace(" UTC", ""),
                "{} — {}".format(summary["cwd"] or "?", summary["first_prompt"] or ""),
            )
        )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--projects-dir", type=Path, default=DEFAULT_PROJECTS_DIR,
                        help="Claude Code のセッション保存先 (既定: ~/.claude/projects)")
    parser.add_argument("--list", action="store_true", help="セッション一覧を表示して終了")
    parser.add_argument("--search", metavar="TERM", help="この語を含むセッションのうち最新のものを書き出す")
    parser.add_argument("--session", metavar="ID", help="セッション ID を直接指定")
    parser.add_argument("--latest", action="store_true", help="直近のセッションを書き出す")
    parser.add_argument("-o", "--output", type=Path, help="出力先 Markdown (既定: 標準出力)")
    parser.add_argument("--limit", type=int, default=800, help="ツール入出力の切り詰め文字数 (0 で無制限)")
    parser.add_argument("--thinking", action="store_true", help="思考ブロックも含める")
    parser.add_argument("--no-tools", dest="tools", action="store_false", help="ツール呼び出しを省く")
    parser.add_argument("--tool-results", action="store_true", help="ツールの実行結果も含める（長くなる）")
    parser.add_argument("--include-sidechains", action="store_true", help="サブエージェントのやり取りも含める")
    options = parser.parse_args(argv)

    sessions = find_sessions(options.projects_dir)

    if options.list:
        return cmd_list(sessions)

    if not sessions:
        print("セッションが見つかりません: {}".format(options.projects_dir), file=sys.stderr)
        return 1

    if options.session:
        picked = next((s for s in sessions if s["id"] == options.session), None)
        if picked is None:
            print("セッション ID が見つかりません: {}".format(options.session), file=sys.stderr)
            return 1
    elif options.search:
        candidates = [s for s in sessions if matches(s, options.search)]
        if not candidates:
            print("'{}' に一致するセッションがありません。--list で確認してください。".format(options.search),
                  file=sys.stderr)
            return 1
        picked = candidates[0]
        if len(candidates) > 1:
            print("{} 件一致。最新の {} を使用します。".format(len(candidates), picked["id"]), file=sys.stderr)
    elif options.latest:
        picked = sessions[0]
    else:
        parser.error("--list / --search / --session / --latest のいずれかを指定してください")

    document = build_document(picked, load_session(picked["path"]), options)

    if options.output:
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(document, encoding="utf-8")
        print("書き出しました: {} ({:,} 文字)".format(options.output, len(document)), file=sys.stderr)
    else:
        sys.stdout.write(document)
    return 0


if __name__ == "__main__":
    sys.exit(main())
