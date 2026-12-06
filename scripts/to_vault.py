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
import json
import re
import sys
from pathlib import Path

import paths
from file_ops import locked, write_text

DEFAULT_VAULT = ""  # 运行期由 paths 解析
ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name: str, fallback="untitled") -> str:
    name = ILLEGAL.sub("_", name).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    name = name[:120].rstrip(" .") or fallback
    if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", name.split(".")[0]):
        name = "_" + name
    return name


def parse_frontmatter(text: str):
    meta = {}
    lines = text.lstrip("\ufeff").splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None, text
    end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
    if end is None:
        return None, text
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if not sep or key != key.strip() or not key:
            continue
        value = value.strip()
        if value.startswith('"'):
            try:
                value, _ = json.JSONDecoder().raw_decode(value)
            except ValueError:
                value = value.strip('"')
        elif value.startswith("'") and value.endswith("'"):
            value = value[1:-1].replace("''", "'")
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0]
        meta[key] = value
    return meta, "".join(lines[end + 1:])


def find_existing(vault: Path, source_key: str):
    if not source_key:
        return None
    for p in vault.rglob("*.md"):
        if p.is_symlink() or not p.resolve().is_relative_to(vault):
            continue
        try:
            with p.open(encoding="utf-8-sig", errors="replace") as stream:
                if stream.readline().strip() != "---":
                    continue
                header = ["---\n"]
                for line in stream:
                    header.append(line)
                    if line.strip() == "---":
                        break
                meta, _ = parse_frontmatter("".join(header))
        except OSError:
            continue
        if meta and meta.get("source_key") == source_key:
            return p
    return None


def next_target(target, reserve_index):
    """Choose a sibling filename while protecting the optional directory index."""
    base = target.stem
    match = re.fullmatch(r"(.+)_([0-9]+)", base)
    number = 2
    if match:
        base, number = match[1], int(match[2]) + 1
    while target.exists() or target.is_symlink() or (reserve_index and target.name.casefold() == "index.md"):
        target = target.with_name(f"{base}_{number}.md")
        number += 1
    return target


def install(vault, args, text, meta):
    relative = Path(args.dir)
    if relative.anchor or ".." in relative.parts:
        raise ValueError("--dir 须为库内的相对目录")
    target_dir = vault / relative
    if target_dir.resolve() != target_dir:
        raise ValueError(f"库内目标目录不可经过链接：{target_dir}")
    fname = safe_name(args.name or meta.get("title") or Path(args.card).stem)
    if not fname.lower().endswith(".md"):
        fname += ".md"
    target = target_dir / fname
    source_key = meta.get("source_key", "")
    duplicate = find_existing(vault, source_key)
    if duplicate and (not args.force or duplicate != target):
        raise ValueError(f"库里已有同 source_key 的卡：{duplicate}。更新时请指定该文件及 --force。")
    if not args.force:
        target = next_target(target, args.index)
    if target.is_symlink() or (args.index and target.name.casefold() == "index.md"):
        raise ValueError(f"目标与索引冲突或是链接：{target}")
    if args.index and (target_dir / "index.md").is_symlink():
        raise ValueError("index.md 不可使用链接")

    print(f"[plan] {target.relative_to(vault)}")
    if args.dry_run:
        return
    target_dir.mkdir(parents=True, exist_ok=True)
    if args.force:
        write_text(target, text)
    else:
        with target.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    print(f"[ok] 写入 {target}")

    if args.index:
        index = target_dir / "index.md"
        body = index.read_text(encoding="utf-8") if index.exists() else f"# {target_dir.name}\n"
        wiki = f"[[{target.stem}]]"
        if wiki not in body:
            title = " ".join(meta.get("title", "").splitlines())
            write_text(index, f"{body.rstrip()}\n- {wiki} — {title}\n")
            print(f"[ok] 索引 {index}")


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
    vault = Path(args.vault).resolve()
    if not vault.is_dir():
        raise SystemExit(f"vault 不存在：{vault}")
    try:
        if args.dry_run:
            install(vault, args, text, meta)
        else:
            with locked(vault):
                install(vault, args, text, meta)
    except (OSError, ValueError) as error:
        ap.exit(1, f"进库失败：{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
