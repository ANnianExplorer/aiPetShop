#!/usr/bin/env python3
"""PetLumina 文档一致性守卫（S1.61）。

单一事实来源：``run_checks()``；CLI 与 ``tests/test_docs_consistency.py`` 共用。

硬门禁（当前真实成立、以后回归会被抓住的不变量）：
- links: docs/**/*.md、根 README.md、AGENTS.md 里相对链接 / 图片目标存在；
- index: docs/README.md 六张索引表：链接指向对应目录、无重复、目录内 *.md 全部被收录；
- metadata: ADR 编号与状态、SPEC 版本（H1 = 索引 = 变更记录最新，变更记录版本唯一且严格递增）、
  PLAN/REPORT 的 S1 号与文件名一致、报告日期与文件名一致；
- citations: 反引号里的 ``docs/...`` 路径存在；
- backlog: docs/BACKLOG.md 的 P0–P3 表列数 / 行数 / ✅ / 未完成名单 vs 统计行，
  以及「原计划 + 新增 − 已清卫生债 = 表行数」；
- readme-summary / root-readme-summary: 两处 BACKLOG 摘要与表一致。

不验（历史遗留或非确定性内容）：正文语义、历史报告里的数字口径。

用法::

    python backend-agent/scripts/check_docs_consistency.py [--docs-dir PATH]

退出码：0 = 全部通过；1 = 有 issue。
"""

from __future__ import annotations

import argparse
import itertools
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DOCS_DIR = REPO_ROOT / "docs"

CHECKS: dict[str, str] = {
    "links": "相对链接 / 图片目标存在",
    "index": "docs/README.md 索引表完整且归位",
    "metadata": "ADR / SPEC / PLAN / REPORT 元数据一致（含变更记录版本唯一递增）",
    "citations": "反引号中的 docs 路径存在",
    "backlog": "BACKLOG 表列数 / 计数与统计行一致",
    "readme-summary": "docs/README.md 的 BACKLOG 摘要一致",
    "root-readme-summary": "根 README 的 BACKLOG 摘要一致",
}
_CHECK_ORDER = tuple(CHECKS)

_PRIORITIES = ("P0", "P1", "P2", "P3")
_PRIORITY_LETTERS = {"P0": "A", "P1": "B", "P2": "C", "P3": "D"}

# docs/README.md 各索引节 → docs/ 下应被完整收录的子目录；None 表示自由组织，不要求目录全覆盖。
_INDEX_DIRS: dict[str, str | None] = {
    "方案/总览": None,
    "SDD": "sdd",
    "SPEC": "spec",
    "ADR": "adr",
    "PLAN": "plans",
    "REPORT": "reports",
}


# ---------------------------------------------------------------------------
# 基础数据结构与小工具
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Issue:
    """一条文档不一致。"""

    check: str
    where: str
    message: str

    def __str__(self) -> str:
        return f"[{self.check}] {self.where}: {self.message}"


@dataclass
class BacklogFacts:
    """从 docs/BACKLOG.md 解析出的、供多处摘要复用的表级事实。"""

    total_rows: int
    counts: dict[str, int]
    undone: dict[str, list[str]]
    base: int | None = None
    added: list[str] | None = None
    cleared: int | None = None
    debt_remaining: int | None = None


@dataclass
class _IndexRow:
    line_no: int
    label: str
    dest: str
    cells: list[str]
    target: Path


def _rel(path: Path, root: Path) -> str:
    """尽量返回相对仓库根的 POSIX 路径（issue 里展示用）。"""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# 链接：[label](dest)、![alt](dest)、[label](<dest>)（不处理引用式链接；当前文档里没有）。
_LINK_RE = re.compile(r"!?\[([^\]\n]*)\]\(\s*(?:<([^>\n]+)>|([^)\s]+))")

# 围栏代码块：``` 或 ~~~ 开头，闭合围栏不少于起始长度。
_FENCE_OPEN_RE = re.compile(r"^(`{3,}|~{3,})")

# 行内反引号 code span（单行）。
_INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")


def _content_lines(text: str) -> list[tuple[int, str]]:
    """返回不在围栏代码块里的 (1-based 行号, 行文本)；围栏行本身也跳过。"""
    out: list[tuple[int, str]] = []
    fence: str | None = None
    for no, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if fence is not None:
            if stripped.startswith(fence) and not stripped[len(fence) :].strip():
                fence = None
            continue
        m = _FENCE_OPEN_RE.match(stripped)
        if m:
            fence = m.group(1)
            continue
        out.append((no, line))
    return out


def _mask_inline_code(line: str) -> str:
    """把反引号 code span 换成等长空格，避免把示例当链接。"""
    return _INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), line)


def _split_table_row(line: str) -> list[str] | None:
    """Markdown 表格行分列：反引号里的 ``|`` 不切，``\\|`` 视作字面量。"""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    body = stripped[1:]
    if body.endswith("|"):
        body = body[:-1]
    cells: list[str] = []
    buf: list[str] = []
    in_code = False
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body) and body[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            buf.append(ch)
        elif ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def _is_separator_row(cells: Sequence[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)


def _collect_table(content: Sequence[tuple[int, str]], start: int) -> list[tuple[int, str]]:
    """从 content 的 start 下标（标题行）之后找第一段连续的表格行。"""
    table: list[tuple[int, str]] = []
    for i in range(start + 1, len(content)):
        _, line = content[i]
        if line.lstrip().startswith("|"):
            table.append(content[i])
        elif table or re.match(r"^#{1,6}\s", line):
            break
    return table


def _table_rows(table: Sequence[tuple[int, str]]) -> list[tuple[int, list[str]]]:
    """去掉表头与分隔行，返回 (行号, cells) 列表。"""
    if not table:
        return []
    body = list(table[1:])
    if body and _is_separator_row(_split_table_row(body[0][1]) or []):
        body = body[1:]
    rows: list[tuple[int, list[str]]] = []
    for no, line in body:
        cells = _split_table_row(line)
        if cells is not None:
            rows.append((no, cells))
    return rows


def _first_h1(lines: Sequence[str]) -> str:
    return next((line for line in lines if line.startswith("# ")), "")


def _clean_status(text: str) -> str:
    return text.strip().strip("*").strip().strip("`").strip()


def _s1_numbers(text: str) -> set[int]:
    return {int(num) for num in re.findall(r"s1\.(\d+)", text, flags=re.IGNORECASE)}


def _fmt_s1(numbers: set[int]) -> str:
    return "、".join(f"S1.{num}" for num in sorted(numbers)) or "（无）"


def _all_undone(facts: BacklogFacts) -> list[str]:
    return [rid for priority in _PRIORITIES for rid in facts.undone.get(priority, [])]


def _is_external_dest(dest: str) -> bool:
    """http(s)/mailto/其他 scheme、协议相对、纯锚点 → 不当作相对文件路径。"""
    return (
        dest.startswith("#")
        or dest.startswith("//")
        or re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*:", dest) is not None
    )


def _paren_group(text: str, start: int) -> tuple[str, int] | None:
    """text[start] 是全角/半角开括号，返回 (括号内文本, 结束后的下标)；支持嵌套。"""
    if start >= len(text) or text[start] not in "（(":
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] in "（(":
            depth += 1
        elif text[i] in "）)":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
    return None


# ---------------------------------------------------------------------------
# 1. links：相对链接 / 图片
# ---------------------------------------------------------------------------


def _check_links(issues: list[Issue], docs_dir: Path, repo_root: Path) -> None:
    files = sorted(docs_dir.rglob("*.md")) if docs_dir.exists() else []
    for extra in (repo_root / "README.md", repo_root / "AGENTS.md"):
        if extra.is_file():
            files.append(extra)
    seen_files: set[Path] = set()
    for path in files:
        resolved = path.resolve()
        if resolved in seen_files:
            continue
        seen_files.add(resolved)
        rel = _rel(path, repo_root)
        for no, line in _content_lines(path.read_text(encoding="utf-8")):
            masked = _mask_inline_code(line)
            for match in _LINK_RE.finditer(masked):
                dest = match.group(2) or match.group(3)
                if _is_external_dest(dest):
                    continue
                path_part = unquote(dest.split("#", 1)[0])
                if not path_part:
                    continue
                if not (path.parent / path_part).resolve().exists():
                    issues.append(Issue("links", f"{rel}:{no}", f"相对链接目标不存在：{dest}"))


# ---------------------------------------------------------------------------
# 2. index：docs/README.md 索引表
# ---------------------------------------------------------------------------


def _load_index(readme: Path, issues: list[Issue] | None = None) -> dict[str, list[_IndexRow]]:
    index: dict[str, list[_IndexRow]] = {key: [] for key in _INDEX_DIRS}
    if not readme.exists():
        return index
    content = _content_lines(readme.read_text(encoding="utf-8"))
    rel_readme = readme.name
    for pos, (_, line) in enumerate(content):
        heading = re.match(r"^###\s+(.+?)\s*$", line)
        if heading is None:
            continue
        key = re.sub(r"\s+", "", heading.group(1))
        if key not in _INDEX_DIRS:
            continue
        for no, cells in _table_rows(_collect_table(content, pos)):
            first = cells[0].strip() if cells else ""
            link = _LINK_RE.search(first)
            if link is None:
                if issues is not None:
                    issues.append(Issue("index", f"{rel_readme}:{no}", f"索引行首列没有 Markdown 链接：{first[:40]!r}"))
                continue
            dest = link.group(2) or link.group(3)
            path_part = unquote(dest.split("#", 1)[0])
            index[key].append(
                _IndexRow(
                    line_no=no,
                    label=link.group(1).strip(),
                    dest=dest,
                    cells=cells,
                    target=(readme.parent / path_part).resolve(),
                )
            )
    return index


def _check_index(issues: list[Issue], docs_dir: Path, index: dict[str, list[_IndexRow]]) -> None:
    rel_readme = _rel(docs_dir / "README.md", docs_dir.parent)
    for key, subdir in _INDEX_DIRS.items():
        rows = index.get(key, [])
        if not rows:
            issues.append(Issue("index", rel_readme, f"找不到「{key}」索引表，或表里没有带链接的数据行"))
            continue
        seen: dict[Path, int] = {}
        listed: set[Path] = set()
        for row in rows:
            where = f"{rel_readme}:{row.line_no}"
            if _is_external_dest(row.dest) or row.dest.startswith("/"):
                issues.append(Issue("index", where, f"索引链接不是 docs 内相对路径：{row.dest}"))
                continue
            target = row.target
            if subdir is not None:
                root = (docs_dir / subdir).resolve()
                if not target.is_relative_to(root):
                    issues.append(Issue("index", where, f"「{key}」表的链接不在 docs/{subdir}/ 下：{row.dest}"))
                    continue
                if target.suffix != ".md":
                    issues.append(Issue("index", where, f"「{key}」表链接不是 .md 文件：{row.dest}"))
                    continue
            if target in seen:
                issues.append(Issue("index", where, f"重复收录：{row.dest}（首次在第 {seen[target]} 行）"))
                continue
            seen[target] = row.line_no
            listed.add(target)
        if subdir is not None:
            expected = set((docs_dir / subdir).rglob("*.md"))
            for path in sorted(expected - listed):
                issues.append(Issue("index", rel_readme, f"未收录：{_rel(path, docs_dir.parent)} 不在「{key}」表"))
    # 「方案 / 总览」虽不要求目录覆盖，但 BACKLOG 是摘要校验的锚点，必须可定位。
    if not any(row.target.name == "BACKLOG.md" for row in index.get("方案/总览", [])):
        issues.append(Issue("index", rel_readme, "「方案 / 总览」表里找不到 BACKLOG.md 行"))


# ---------------------------------------------------------------------------
# 3. metadata：ADR 编号/状态、SPEC 版本、S1 号、报告日期
# ---------------------------------------------------------------------------


def _row_for(rows: Sequence[_IndexRow], path: Path) -> _IndexRow | None:
    target = path.resolve()
    return next((row for row in rows if row.target == target), None)


def _check_metadata(issues: list[Issue], docs_dir: Path, index: dict[str, list[_IndexRow]]) -> None:
    repo_root = docs_dir.parent
    rel_readme = _rel(docs_dir / "README.md", repo_root)

    # --- ADR ---
    for path in sorted((docs_dir / "adr").glob("*.md")):
        rel = _rel(path, repo_root)
        nm = re.match(r"^(\d{4})-", path.name)
        number = nm.group(1) if nm else None
        if number is None:
            issues.append(Issue("metadata", rel, "ADR 文件名不是 0001-xxx.md 格式"))
        text = path.read_text(encoding="utf-8")
        h1 = _first_h1(text.splitlines())
        hm = re.match(r"^#\s+ADR-(\d{4})\b", h1)
        if hm is None:
            issues.append(Issue("metadata", rel, "H1 不是 `# ADR-XXXX …` 格式"))
        elif number is not None and hm.group(1) != number:
            issues.append(Issue("metadata", rel, f"H1 编号 ADR-{hm.group(1)} 与文件名编号 {number} 不一致"))
        sm = re.search(r"^\s*[-*]\s*状态\s*[:：]\s*(.+?)\s*$", text, re.MULTILINE)
        file_status = _clean_status(sm.group(1)) if sm else None
        if file_status is None:
            issues.append(Issue("metadata", rel, "缺少 `- 状态：…` 声明"))
        row = _row_for(index.get("ADR", []), path)
        if row is None:
            continue
        where = f"{rel_readme}:{row.line_no}"
        lm = re.search(r"ADR-(\d{4})", row.label)
        if lm is None:
            issues.append(Issue("metadata", where, f"ADR 表编号列不是 ADR-XXXX：{row.label!r}"))
        elif number is not None and lm.group(1) != number:
            issues.append(Issue("metadata", where, f"ADR 表编号 {row.label} 与目标文件编号 {number} 不一致"))
        if len(row.cells) < 3:
            issues.append(Issue("metadata", where, "ADR 表行缺少状态列"))
        elif file_status is not None:
            table_status = _clean_status(row.cells[2])
            if table_status != file_status and not file_status.startswith(table_status):
                issues.append(
                    Issue("metadata", where, f"ADR 表状态「{table_status}」与文件状态「{file_status}」不一致")
                )

    # --- SPEC ---
    for path in sorted((docs_dir / "spec").glob("*.md")):
        rel = _rel(path, repo_root)
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        h1 = _first_h1(lines)
        hv = re.search(r"\bv(\d+\.\d+)\b", h1)
        h1_ver = hv.group(1) if hv else None
        if h1_ver is None:
            issues.append(Issue("metadata", rel, f"H1 缺少 vX.Y 版本号：{h1[:60]!r}"))

        cl_versions: list[str] = []
        cl_rows: list[tuple[int, str]] = []
        content = [(no, line) for no, line in enumerate(lines, 1)]
        for i, line in enumerate(lines):
            if not re.match(r"^#{2,4}\s+.*变更记录", line):
                continue
            for row_no, cells in _table_rows(_collect_table(content, i)):
                cm = re.fullmatch(r"v(\d+\.\d+)", cells[0].strip()) if cells else None
                if cm:
                    cl_versions.append(cm.group(1))
                    cl_rows.append((row_no, cm.group(1)))
            break
        if not cl_versions:
            issues.append(Issue("metadata", rel, "找不到「变更记录」表，或表内没有 vX.Y 行"))
        else:

            def _vkey(version: str) -> tuple[int, ...]:
                return tuple(int(part) for part in version.split("."))

            latest = max(cl_versions, key=_vkey)
            if h1_ver is not None and latest != h1_ver:
                issues.append(Issue("metadata", rel, f"H1 版本 v{h1_ver} 不是变更记录最新版本 v{latest}"))
            if h1_ver is not None and cl_versions[-1] != h1_ver:
                issues.append(
                    Issue("metadata", rel, f"变更记录最后一行是 v{cl_versions[-1]}，不是 H1 版本 v{h1_ver}")
                )

            seen_lines: dict[str, list[int]] = {}
            for row_no, version in cl_rows:
                seen_lines.setdefault(version, []).append(row_no)
            for version, row_nos in seen_lines.items():
                if len(row_nos) > 1:
                    issues.append(
                        Issue(
                            "metadata",
                            f"{rel}:{row_nos[1]}",
                            f"变更记录版本 v{version} 重复出现"
                            f"（第 {'、'.join(str(n) for n in row_nos)} 行）",
                        )
                    )
            for (prev_no, prev_ver), (cur_no, cur_ver) in itertools.pairwise(cl_rows):
                if _vkey(cur_ver) <= _vkey(prev_ver):
                    issues.append(
                        Issue(
                            "metadata",
                            f"{rel}:{cur_no}",
                            f"变更记录版本未严格递增：第 {prev_no} 行 v{prev_ver} 后出现 v{cur_ver}",
                        )
                    )

        row = _row_for(index.get("SPEC", []), path)
        if row is not None:
            where = f"{rel_readme}:{row.line_no}"
            version_cell = row.cells[1].strip() if len(row.cells) > 1 else ""
            vm = re.fullmatch(r"v(\d+\.\d+)", version_cell)
            if vm is None:
                issues.append(Issue("metadata", where, f"SPEC 表版本列无法解析：{version_cell!r}"))
            elif h1_ver is not None and vm.group(1) != h1_ver:
                issues.append(Issue("metadata", where, f"SPEC 表版本 {version_cell} 与 H1 的 v{h1_ver} 不一致"))

    # --- PLAN / REPORT 的 S1 号 vs 文件名 ---
    for key in ("PLAN", "REPORT"):
        for row in index.get(key, []):
            where = f"{rel_readme}:{row.line_no}"
            if len(row.cells) < 2:
                issues.append(Issue("metadata", where, f"{key} 表行缺少描述列"))
                continue
            described = _s1_numbers(row.cells[1])
            in_name = _s1_numbers(row.target.name)
            if described != in_name:
                issues.append(
                    Issue(
                        "metadata",
                        where,
                        f"{key} 表描述的 S1 号 {_fmt_s1(described)} 与文件名 {_fmt_s1(in_name)} 不一致",
                    )
                )

    # --- 报告日期 ---
    for path in sorted((docs_dir / "reports").glob("*.md")):
        rel = _rel(path, repo_root)
        nm = re.match(r"^(\d{4}-\d{2}-\d{2})-", path.name)
        if nm is None:
            issues.append(Issue("metadata", rel, "报告文件名不是 YYYY-MM-DD-… 格式"))
            continue
        date = nm.group(1)
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        for no, line in enumerate(lines[:20], 1):
            dm = re.match(r"^\s*[-*]\s*日期\s*[:：]\s*(.+?)\s*$", line)
            if dm is None:
                continue
            found = re.search(r"\d{4}-\d{2}-\d{2}", dm.group(1))
            if found is None:
                issues.append(
                    Issue("metadata", f"{rel}:{no}", f"日期行里找不到 YYYY-MM-DD：{dm.group(1)[:40]!r}")
                )
            elif found.group(0) != date:
                issues.append(
                    Issue(
                        "metadata",
                        f"{rel}:{no}",
                        f"`- 日期：{found.group(0)}` 与文件名日期 {date} 不一致",
                    )
                )
            break
        h1 = _first_h1(lines)
        h1_dates = re.findall(r"\d{4}-\d{2}-\d{2}", h1)
        if h1_dates and date not in h1_dates:
            issues.append(
                Issue("metadata", rel, f"标题里的日期 {'、'.join(h1_dates)} 与文件名日期 {date} 不一致")
            )


# ---------------------------------------------------------------------------
# 4. citations：反引号里的 docs/... 路径
# ---------------------------------------------------------------------------

_CODE_SPAN_RE = re.compile(r"`([^`\n]+)`")
_WILDCARD_CHARS = ("*", "?", "<", ">", "{", "}", "…")


def _check_citations(issues: list[Issue], repo_root: Path) -> None:
    docs_dir = repo_root / "docs"
    files = sorted(docs_dir.rglob("*.md")) if docs_dir.exists() else []
    for extra in (repo_root / "README.md", repo_root / "AGENTS.md"):
        if extra.is_file():
            files.append(extra)
    seen_files: set[Path] = set()
    for path in files:
        resolved = path.resolve()
        if resolved in seen_files:
            continue
        seen_files.add(resolved)
        rel = _rel(path, repo_root)
        for no, line in _content_lines(path.read_text(encoding="utf-8")):
            for match in _CODE_SPAN_RE.finditer(line):
                span = match.group(1).strip()
                if not span.startswith("docs/"):
                    continue
                if any(ch in span for ch in _WILDCARD_CHARS) or any(ch.isspace() for ch in span):
                    continue
                clean = span.split("#", 1)[0].rstrip(".,;:，。；：")
                # 允许报告里常见的 `docs/xxx.md:14` / `docs/xxx.md:14-18` 行号引用：
                # 去掉尾部行号后再查文件是否存在。
                clean = re.sub(r":\d+(?:\s*[-–—]\s*\d+)?$", "", clean)
                if not clean.startswith("docs/"):
                    continue
                if not (repo_root / clean).exists():
                    issues.append(Issue("citations", f"{rel}:{no}", f"反引号引用的路径不存在：{clean}"))


# ---------------------------------------------------------------------------
# 5. backlog：BACKLOG 表 vs 统计行
# ---------------------------------------------------------------------------

_PRIORITY_HEADING_RE = re.compile(r"^##\s+\d+\.\s*P([0-3])")
_PRIORITY_TOTAL_RE = re.compile(r"P([0-3])\s+(\d+)\s*条")
_REMAIN_RE = re.compile(
    r"剩\s*(\d+)\s*条\s*[：:]?\s*(?:[（(]([^（）()]*)[）)]|([A-D]\d+(?:\s*[、,，/]\s*[A-D]\d+)*))?"
)
_ROW_ID_RE = re.compile(r"^[A-D]\d+$")
_SUMMARY_RE = re.compile(
    r"剩余\s*(\d+)\s*条\s*[（(]\s*P1\s*(\d+)\s*\+\s*P2\s*(\d+)\s*\+\s*P3\s*(\d+)\s*[）)]"
)


def _check_backlog(issues: list[Issue], docs_dir: Path) -> BacklogFacts | None:
    path = docs_dir / "BACKLOG.md"
    rel = _rel(path, docs_dir.parent)
    if not path.exists():
        issues.append(Issue("backlog", rel, "文件不存在"))
        return None
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    # --- P0–P3 表 ---
    order: dict[str, list[str]] = {priority: [] for priority in _PRIORITIES}
    rows: dict[str, tuple[str, int, bool]] = {}
    header_cols: dict[str, int] = {}
    current: str | None = None
    for no, line in enumerate(lines, 1):
        heading = _PRIORITY_HEADING_RE.match(line)
        if heading is not None:
            current = f"P{heading.group(1)}"
            continue
        if line.startswith("## "):
            current = None
            continue
        if current is None or not line.lstrip().startswith("|"):
            continue
        cells = _split_table_row(line) or []
        if current not in header_cols:
            header_cols[current] = len(cells)
            continue
        if _is_separator_row(cells):
            if len(cells) != header_cols[current]:
                issues.append(
                    Issue(
                        "backlog",
                        f"{rel}:{no}",
                        f"{current} 表分隔行有 {len(cells)} 列，表头是 {header_cols[current]} 列",
                    )
                )
            continue
        if len(cells) != header_cols[current]:
            issues.append(
                Issue(
                    "backlog",
                    f"{rel}:{no}",
                    f"{current} 表第 {no} 行有 {len(cells)} 列，表头是 {header_cols[current]} 列"
                    "（GFM 会丢弃多余列；请补齐或删减到一致）",
                )
            )
        rid_m = _ROW_ID_RE.match(cells[0]) if cells else None
        if rid_m is None or not cells[0]:
            continue
        rid = cells[0]
        if rid in rows:
            issues.append(Issue("backlog", f"{rel}:{no}", f"ID {rid} 重复定义（首次见第 {rows[rid][1]} 行）"))
            continue
        if rid[0] != _PRIORITY_LETTERS[current]:
            issues.append(
                Issue("backlog", f"{rel}:{no}", f"ID {rid} 位于 {current} 表，但前缀应为 {_PRIORITY_LETTERS[current]}")
            )
        if len(cells) < 2:
            issues.append(Issue("backlog", f"{rel}:{no}", f"{rid} 行缺少缺口列，无法判定是否完成"))
        done = len(cells) > 1 and "✅" in cells[1]
        rows[rid] = (current, no, done)
        order[current].append(rid)

    counts = {priority: len(order[priority]) for priority in _PRIORITIES}
    undone = {
        priority: [rid for rid in order[priority] if not rows[rid][2]] for priority in _PRIORITIES
    }
    total = sum(counts.values())
    for priority in _PRIORITIES:
        if not order[priority]:
            issues.append(Issue("backlog", rel, f"缺少 {priority} 表，或表内没有任何 ID 行"))
    facts = BacklogFacts(total_rows=total, counts=counts, undone=undone)

    # --- 统计行 ---
    stat_no = next((i for i, line in enumerate(lines, 1) if line.startswith("统计：")), None)
    if stat_no is None:
        issues.append(Issue("backlog", rel, "找不到以「统计：」开头的统计行"))
        return facts
    stat = lines[stat_no - 1]
    where = f"{rel}:{stat_no}"
    bold_m = re.search(r"统计：\s*\*\*(.+?)\*\*", stat)
    if bold_m is None:
        issues.append(Issue("backlog", where, "统计行缺少 `统计：**…**` 加粗统计块"))
        bold, rest = "", stat
    else:
        bold = bold_m.group(1)
        rest = stat[bold_m.end() :]

    parsed: dict[str, tuple[int, str | None]] = {}
    pos = 0
    while True:
        gm = _PRIORITY_TOTAL_RE.search(bold, pos)
        if gm is None:
            break
        priority = f"P{gm.group(1)}"
        declared_total = int(gm.group(2))
        group: str | None = None
        j = gm.end()
        while j < len(bold) and bold[j].isspace():
            j += 1
        pos = gm.end()
        if j < len(bold) and bold[j] in "（(":
            pg = _paren_group(bold, j)
            if pg is not None:
                group, pos = pg
        if priority in parsed:
            issues.append(Issue("backlog", where, f"{priority} 统计项重复出现"))
            continue
        parsed[priority] = (declared_total, group)

    for priority in _PRIORITIES:
        entry = parsed.get(priority)
        if entry is None:
            issues.append(Issue("backlog", where, f"统计块缺少 {priority} 的「N 条」"))
            continue
        declared_total, group = entry
        actual_total = counts[priority]
        if declared_total != actual_total:
            issues.append(
                Issue("backlog", where, f"统计块写 {priority} {declared_total} 条，但 {priority} 表实际 {actual_total} 条")
            )
        actual_undone = undone[priority]
        if group is None:
            if actual_undone:
                issues.append(
                    Issue(
                        "backlog",
                        where,
                        f"{priority} 统计块没有「剩 N 条」，但表里有未完成项：{'、'.join(actual_undone)}",
                    )
                )
            continue
        remain = _REMAIN_RE.search(group)
        if remain is None:
            if actual_undone:
                issues.append(
                    Issue(
                        "backlog",
                        where,
                        f"{priority} 统计块没有「剩 N 条」，但表里有未完成项：{'、'.join(actual_undone)}",
                    )
                )
            continue
        remain_n = int(remain.group(1))
        names = re.findall(r"[A-D]\d+", remain.group(2) or remain.group(3) or "")
        if remain_n != len(actual_undone):
            issues.append(
                Issue(
                    "backlog",
                    where,
                    f"{priority} 统计块写「剩 {remain_n} 条」，表里实际剩 {len(actual_undone)} 条（{'、'.join(actual_undone) or '无'}）",
                )
            )
        if names and set(names) != set(actual_undone):
            issues.append(
                Issue(
                    "backlog",
                    where,
                    f"{priority} 统计块列的未完成名单 {'、'.join(names)} 与表里的未完成名单 {'、'.join(actual_undone) or '无'} 不一致",
                )
            )

    # --- 汇总「剩余 N 条（P1 a + P2 b + P3 c）」 ---
    total_undone = sum(len(value) for value in undone.values())
    sm = _SUMMARY_RE.search(rest)
    if sm is None:
        issues.append(Issue("backlog", where, "找不到「剩余 N 条（P1 a + P2 b + P3 c）」汇总"))
    else:
        declared_n, p1, p2, p3 = (int(value) for value in sm.groups())
        if declared_n != total_undone:
            issues.append(
                Issue(
                    "backlog",
                    where,
                    f"汇总写剩余 {declared_n} 条，表里实际未完成 {total_undone} 条（{'、'.join(_all_undone(facts)) or '无'}）",
                )
            )
        for priority, value in (("P1", p1), ("P2", p2), ("P3", p3)):
            actual_n = len(undone[priority])
            if value != actual_n:
                issues.append(
                    Issue("backlog", where, f"汇总写 {priority} {value} 条，表里实际 {priority} 未完成 {actual_n} 条")
                )
        if declared_n != p1 + p2 + p3:
            issues.append(
                Issue(
                    "backlog",
                    where,
                    f"汇总的 {declared_n} 条不等于 P1+P2+P3 = {p1 + p2 + p3}（P0 有未完成项时也要计入总数）",
                )
            )

    # --- 已清卫生债 + 「原计划 + 新增」算术 ---
    cleared: int | None = None
    cm = re.search(r"E1\s*[–—\-~至]\s*E(\d+)\s*(?:全部|已全部|已)?\s*完成", text)
    debt_heading = re.search(r"^#+\s+.*原项目卫生债.*已清零", text, re.MULTILINE)
    if cm is not None and debt_heading is not None:
        cleared = int(cm.group(1))
    else:
        issues.append(
            Issue("backlog", rel, "无法从 §5 解析「原项目卫生债…已清零」与「E1–Exx 全部完成」")
        )
    facts.cleared = cleared

    dm = re.search(r"原项目卫生债\s*(\d+)\s*条", bold)
    if dm is not None:
        facts.debt_remaining = int(dm.group(1))
        if cleared is not None and facts.debt_remaining != 0:
            issues.append(
                Issue(
                    "backlog",
                    where,
                    f"统计块写原项目卫生债 {facts.debt_remaining} 条，但 §5 写 E1–E{cleared} 全部完成",
                )
            )

    am = re.search(r"原计划\s*(\d+)\s*条\s*\+\s*新增\s*([^，,。；;]+)", rest)
    if am is None:
        issues.append(Issue("backlog", where, "找不到「原计划 N 条 + 新增 <ID>」"))
    else:
        base = int(am.group(1))
        raw_added = re.findall(r"[A-D]\d+", am.group(2))
        added = list(dict.fromkeys(raw_added))
        facts.base = base
        facts.added = added
        if not added:
            issues.append(Issue("backlog", where, f"「新增」后解析不到条目 ID：{am.group(2).strip()[:40]!r}"))
        if len(added) != len(raw_added):
            issues.append(Issue("backlog", where, f"「新增」名单有重复条目：{'、'.join(raw_added)}"))
        for added_id in added:
            if added_id not in rows:
                issues.append(Issue("backlog", where, f"「新增」里的 {added_id} 在 P0–P3 表中不存在"))
        if cleared is not None:
            expected = base - cleared + len(added)
            if expected != total:
                issues.append(
                    Issue(
                        "backlog",
                        where,
                        f"原计划 {base} 条 + 新增 {len(added)} 条 - 已清卫生债 {cleared} 条 = {expected}，但 P0–P3 表共 {total} 条",
                    )
                )

    return facts


# ---------------------------------------------------------------------------
# 6. readme-summary：docs/README.md 的 BACKLOG 摘要
# ---------------------------------------------------------------------------


def _check_readme_summary(
    issues: list[Issue], docs_dir: Path, index: dict[str, list[_IndexRow]], facts: BacklogFacts | None
) -> None:
    rel = _rel(docs_dir / "README.md", docs_dir.parent)
    row = next((item for item in index.get("方案/总览", []) if item.target.name == "BACKLOG.md"), None)
    if row is None:
        issues.append(Issue("readme-summary", rel, "「方案 / 总览」表里找不到 BACKLOG.md 行"))
        return
    if facts is None:
        return
    where = f"{rel}:{row.line_no}"
    text = " ".join(row.cells[1:])
    head = text.partition("当前剩")[0]

    counts = {f"P{m.group(1)}": int(m.group(2)) for m in re.finditer(r"P([0-3])\s+(\d+)\s*条", head)}
    for priority in _PRIORITIES:
        value = counts.get(priority)
        if value is None:
            issues.append(Issue("readme-summary", where, f"摘要里找不到 {priority} 的「N 条」"))
        elif value != facts.counts[priority]:
            issues.append(
                Issue(
                    "readme-summary",
                    where,
                    f"摘要写 {priority} {value} 条，BACKLOG 表实际 {priority} {facts.counts[priority]} 条",
                )
            )

    total_undone = sum(len(value) for value in facts.undone.values())
    rm = re.search(r"当前剩\s*(\d+)\s*条\s*[（(]\s*P1\s*(\d+)\s*\+\s*P2\s*(\d+)\s*\+\s*P3\s*(\d+)", text)
    if rm is None:
        issues.append(Issue("readme-summary", where, "摘要里找不到「当前剩 N 条（P1 a + P2 b + P3 c…」"))
    else:
        declared_n, p1, p2, p3 = (int(value) for value in rm.groups())
        if declared_n != total_undone:
            issues.append(
                Issue(
                    "readme-summary",
                    where,
                    f"摘要写当前剩 {declared_n} 条，BACKLOG 表实际未完成 {total_undone} 条（{'、'.join(_all_undone(facts)) or '无'}）",
                )
            )
        for priority, value in (("P1", p1), ("P2", p2), ("P3", p3)):
            actual_n = len(facts.undone[priority])
            if value != actual_n:
                issues.append(
                    Issue(
                        "readme-summary",
                        where,
                        f"摘要写 {priority} 剩 {value} 条，BACKLOG 表实际 {priority} 未完成 {actual_n} 条",
                    )
                )
        if declared_n != p1 + p2 + p3:
            issues.append(
                Issue(
                    "readme-summary",
                    where,
                    f"摘要的 {declared_n} 条不等于 P1+P2+P3 = {p1 + p2 + p3}（P0 有未完成项时也要计入总数）",
                )
            )

    dm = re.search(r"原项目卫生债\s*(\d+)\s*条", text)
    if dm is not None and facts.cleared is not None and int(dm.group(1)) != 0:
        issues.append(
            Issue("readme-summary", where, f"摘要写原项目卫生债 {dm.group(1)} 条，但 BACKLOG §5 写已清零")
        )
    em = re.search(r"E1\s*[–—\-~至]\s*E(\d+)", text)
    if em is not None and facts.cleared is not None and int(em.group(1)) != facts.cleared:
        issues.append(
            Issue(
                "readme-summary",
                where,
                f"摘要写 E1–E{em.group(1)} 已修，但 BACKLOG §5 写 E1–E{facts.cleared} 全部完成",
            )
        )


# ---------------------------------------------------------------------------
# 7. root-readme-summary：根 README 的「还差什么」行
# ---------------------------------------------------------------------------


def _check_root_readme_summary(issues: list[Issue], repo_root: Path, facts: BacklogFacts | None) -> None:
    path = repo_root / "README.md"
    if not path.exists() or facts is None:
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    found: tuple[int, str] | None = None
    for no, line in enumerate(lines, 1):
        if "BACKLOG.md" in line and "还差什么" in line:
            found = (no, line)
            break
    if found is None:
        issues.append(Issue("root-readme-summary", "README.md", "找不到带「还差什么」的 BACKLOG 摘要行"))
        return
    no, line = found
    where = f"README.md:{no}"
    total_undone = sum(len(value) for value in facts.undone.values())
    all_undone = _all_undone(facts)

    am = re.search(r"原\s*(\d+)\s*条\s*\+\s*新增\s*([^，,。；;）)]+)", line)
    if am is None:
        issues.append(Issue("root-readme-summary", where, "找不到「原 N 条 + 新增 <ID>」"))
    else:
        base = int(am.group(1))
        added = list(dict.fromkeys(re.findall(r"[A-D]\d+", am.group(2))))
        if facts.cleared is not None:
            expected = base - facts.cleared + len(added)
            if expected != facts.total_rows:
                issues.append(
                    Issue(
                        "root-readme-summary",
                        where,
                        f"原 {base} 条 + 新增 {len(added)} 条 - 已清卫生债 {facts.cleared} 条 = {expected}，但 BACKLOG P0–P3 表共 {facts.total_rows} 条",
                    )
                )
        if facts.added is not None and set(added) != set(facts.added):
            issues.append(
                Issue(
                    "root-readme-summary",
                    where,
                    f"「新增」名单 {'、'.join(added) or '无'} 与 BACKLOG 统计行的 {'、'.join(facts.added) or '无'} 不一致",
                )
            )

    rm = re.search(r"剩\s*(\d+)\s*条\s*[：:]\s*([^；;。）)]*)", line)
    if rm is None:
        issues.append(Issue("root-readme-summary", where, "找不到「剩 N 条：<未完成名单>」"))
    else:
        declared_n = int(rm.group(1))
        names = re.findall(r"[A-D]\d+", rm.group(2))
        if declared_n != total_undone:
            issues.append(
                Issue(
                    "root-readme-summary",
                    where,
                    f"写剩 {declared_n} 条，但 BACKLOG 表实际未完成 {total_undone} 条（{'、'.join(all_undone) or '无'}）",
                )
            )
        if set(names) != set(all_undone):
            issues.append(
                Issue(
                    "root-readme-summary",
                    where,
                    f"未完成名单 {'、'.join(names) or '无'} 与 BACKLOG 表 {'、'.join(all_undone) or '无'} 不一致",
                )
            )

    hm = re.search(r"卫生债\s*E1\s*[–—\-~至]\s*E(\d+)\s*已清零", line)
    if hm is not None and facts.cleared is not None and int(hm.group(1)) != facts.cleared:
        issues.append(
            Issue(
                "root-readme-summary",
                where,
                f"写 E1–E{hm.group(1)} 已清零，但 BACKLOG §5 写 E1–E{facts.cleared} 全部完成",
            )
        )


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def _issue_sort_key(issue: Issue) -> tuple[int, str, str]:
    order = _CHECK_ORDER.index(issue.check) if issue.check in _CHECK_ORDER else len(_CHECK_ORDER)
    where = re.sub(r":(\d+)$", lambda m: ":" + m.group(1).zfill(6), issue.where)
    return (order, where, issue.message)


def run_checks(docs_dir: Path | str = DEFAULT_DOCS_DIR) -> list[Issue]:
    """执行全部文档一致性检查，返回按 check 分组排序的 issue 列表（空 = 全部通过）。"""
    docs_dir = Path(docs_dir).resolve()
    repo_root = docs_dir.parent
    if not docs_dir.is_dir():
        return [Issue("config", str(docs_dir), "docs 目录不存在")]
    issues: list[Issue] = []
    _check_links(issues, docs_dir, repo_root)
    index = _load_index(docs_dir / "README.md", issues)
    _check_index(issues, docs_dir, index)
    _check_metadata(issues, docs_dir, index)
    _check_citations(issues, repo_root)
    facts = _check_backlog(issues, docs_dir)
    _check_readme_summary(issues, docs_dir, index, facts)
    _check_root_readme_summary(issues, repo_root, facts)
    return sorted(issues, key=_issue_sort_key)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PetLumina 文档一致性守卫（索引 / 链接 / 元数据 / BACKLOG 统计）")
    parser.add_argument("--docs-dir", type=Path, default=DEFAULT_DOCS_DIR, help="docs 目录（默认仓库 docs/）")
    args = parser.parse_args(argv)
    issues = run_checks(args.docs_dir)
    if not issues:
        print(f"OK：{len(CHECKS)} 组文档一致性检查全部通过（docs={args.docs_dir}）")
        return 0
    print(f"FAIL：{len(issues)} 项文档不一致（docs={args.docs_dir}）")
    current: str | None = None
    for issue in issues:
        if issue.check != current:
            current = issue.check
            print(f"\n[{issue.check}] {CHECKS.get(issue.check, '')}")
        print(f"  {issue.where}: {issue.message}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
