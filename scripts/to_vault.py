"""来源卡进库：把工作区里的卡片写进 Obsidian vault（带校验、防覆盖、可选索引）

用法：
    # 先看会写到哪（不落盘）
    python note_to_vault.py --card "research/证据/xxx/来源卡-草稿.md" --dir "学习/领域/游戏特效/《鸣潮》绯雪材质还原" --dry-run

    # 真写
    python note_to_vault.py --card "..." --dir "学习/知识库/动机与自我管理" --name "抖音-如何在逆境中坚持前进.md"

    # 同时在该目录 index.md 里登记一行
    python note_to_vault.py --card "..." --dir "..." --index

设计原则：
1. 不覆盖已有文件（除非 --force）；同名不同 source_key 会加后缀。
2. 同一 source_key 已存在于库里时直接拒绝（防重复建卡）。
3. 文件名做 Windows 非法字符清理。
"""
import argparse
import os
import re
import sys
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

DEFAULT_VAULT = ""  # 运行期由 paths 解析
ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name: str, fallback="untitled") -> str:
    name = ILLEGAL.sub("_", name).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    return name[:120] or fallback


def parse_frontmatter(text: str):
    meta = {}
    if not text.startswith("---"):
        return None, text
    end = text.find("\n---", 3)
    if end == -1:
        return None, text
    head = text[3:end]
    body = text[end + 4:]
    for line in head.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, body


def find_existing(vault: Path, source_key: str):
    if not source_key:
        return None
    needle = f'source_key: "{source_key}"'
    for p in vault.rglob("*.md"):
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:1200]
        except Exception:
            continue
        if needle in head or f"source_key: {source_key}" in head:
            return p
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True, help="工作区里的卡片路径")
    ap.add_argument("--vault", default=paths.get("vault") or "")
    ap.add_argument("--dir", required=True, help="库内相对目录，如 学习/领域/游戏特效/《鸣潮》绯雪材质还原")
    ap.add_argument("--name", help="库内文件名（默认用卡片 title）")
    ap.add_argument("--index", action="store_true", help="在该目录 index.md 追加链接")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    card = Path(args.card)
    if not card.exists():
        raise SystemExit(f"卡片不存在：{card}")
    text = card.read_text(encoding="utf-8")
    meta, _ = parse_frontmatter(text)
    if meta is None:
        raise SystemExit("卡片没有 YAML frontmatter（--- 开头），不符合库规范")
    if not meta.get("type"):
        raise SystemExit("frontmatter 缺 type 字段")
    if meta.get("type") == "source" and not meta.get("source_key"):
        raise SystemExit("source 类型缺 source_key")

    if not args.vault:
        raise SystemExit("没配置 vault：python scripts/setup.py config --vault \"<你的库路径>\"")
    vault = Path(args.vault)
    if not vault.exists():
        raise SystemExit(f"vault 不存在：{vault}")

    source_key = meta.get("source_key", "")
    dup = find_existing(vault, source_key)
    if dup and not args.force:
        raise SystemExit(f"库里已有同 source_key 的卡：{dup}\n（确实要重写加 --force）")

    target_dir = vault / args.dir
    fname = safe_name(args.name or meta.get("title") or card.stem)
    if not fname.endswith(".md"):
        fname += ".md"
    target = target_dir / fname

    if target.exists() and not args.force:
        stem = safe_name(Path(fname).stem)
        m = re.search(r"_(\d+)$", stem)
        n = int(m.group(1)) + 1 if m else 2
        base = re.sub(r"_\d+$", "", stem)
        target = target_dir / f"{base}_{n}.md"

    rel = target.relative_to(vault)
    print(f"[plan] {rel}")
    print(f"       来源 {card}  ({len(text)} 字符)")
    if meta:
        print(f"       type={meta.get('type')} source_key={source_key or '-'} status={meta.get('status','-')}")
    if args.dry_run:
        print("[dry-run] 未写盘")
        return 0

    target_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"[ok] 写入 {target}")

    if args.index:
        index = target_dir / "index.md"
        link = f"- [[{target.stem}]] — {meta.get('title','')}"
        if index.exists():
            body = index.read_text(encoding="utf-8")
        else:
            body = f"# {Path(args.dir).name}\n\n"
        if f"[[{target.stem}]]" not in body:
            index.write_text(body.rstrip() + "\n" + link + "\n", encoding="utf-8")
            print(f"[ok] 索引 {index}")
        else:
            print(f"[skip] 索引里已有这一行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
