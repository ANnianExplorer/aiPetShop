"""文档一致性守卫（S1.61）的单测。

两层：
1. 真实仓库：run_checks() 必须为空（docs 的索引、链接、元数据、BACKLOG 统计不漂移）；
2. 最小夹具：每条规则用「改坏一处」的负控证明真的会报错（不是只会报 green）。

规则实现只有一份：scripts/check_docs_consistency.py 的 run_checks()。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_docs_consistency import CHECKS, Issue, main, run_checks

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = REPO_ROOT / "docs"


def _base_files() -> dict[str, str]:
    """一个满足全部规则的最小仓库：1 ADR / 1 SPEC / 1 PLAN / 1 REPORT / 4 条 BACKLOG。"""
    return {
        "README.md": (
            "# 示例仓库\n\n"
            "文档入口：[docs/README.md](./docs/README.md)。\n\n"
            "**还差什么**见 [docs/BACKLOG.md](./docs/BACKLOG.md)"
            "（原 5 条 + 新增 C1，剩 2 条：B1、D1；卫生债 E1–E2 已清零）。\n"
        ),
        "AGENTS.md": "# 约定\n\n见 [README](README.md)。\n",
        "docs/README.md": (
            "# 文档地图\n\n"
            "### 方案 / 总览\n\n"
            "| 文档 | 内容 |\n"
            "| --- | --- |\n"
            "| [pet-agent-architecture.md](pet-agent-architecture.md) | 总体方案 |\n"
            "| [BACKLOG.md](BACKLOG.md) | 未完成事项清单：P0 1 条 / P1 1 条 / P2 1 条 / P3 1 条 / "
            "原项目卫生债 0 条（E1–E2 已修），当前剩 2 条（P1 1 + P2 0 + P3 1；D5 已收尾），每条带验收标准 |\n\n"
            "### SDD\n\n"
            "| 文档 | 内容 |\n"
            "| --- | --- |\n"
            "| [sdd/pet-agent-sdd.md](sdd/pet-agent-sdd.md) | 软件设计说明 |\n\n"
            "### SPEC\n\n"
            "| 文档 | 版本 | 内容 |\n"
            "| --- | --- | --- |\n"
            "| [spec/agent-runtime-api.md](spec/agent-runtime-api.md) | v1.0 | 示例契约 |\n\n"
            "### ADR\n\n"
            "| 编号 | 决策 | 状态 |\n"
            "| --- | --- | --- |\n"
            "| [ADR-0001](adr/0001-foo.md) | 示例决策 | Accepted |\n\n"
            "### PLAN\n\n"
            "| 文档 | 范围 | 状态 |\n"
            "| --- | --- | --- |\n"
            "| [plans/s1.1-foo.md](plans/s1.1-foo.md) | S1.1 示例计划 | 已完成 |\n\n"
            "### REPORT\n\n"
            "| 文档 | 里程碑 | 结论 |\n"
            "| --- | --- | --- |\n"
            "| [reports/2025-01-02-s1.1-foo.md](reports/2025-01-02-s1.1-foo.md) | S1.1 示例交付 | 通过 |\n"
        ),
        "docs/BACKLOG.md": (
            "# 待办清单\n\n"
            "统计：**P0 1 条（A1 已交付）· P1 1 条（剩 1 条 B1）· P2 1 条（C1 已交付）· "
            "P3 1 条（剩 1 条 D1）· 原项目卫生债 0 条**，原计划 5 条 + 新增 C1，剩余 2 条"
            "（P1 1 + P2 0 + P3 1）。\n\n"
            "## 1. P0：示例\n\n"
            "| # | 缺口 | 现状 | 依赖 / 卡点 | 验收标准 | 估算 |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| A1 | ✅ 已完成 | 已完成 | — | 已验收 | ✅ |\n\n"
            "## 2. P1：示例\n\n"
            "| # | 缺口 | 现状 | 依赖 / 卡点 | 验收标准 | 估算 |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| B1 | **待办** | 未做 | — | 待验收 | 1 天 |\n\n"
            "## 3. P2：示例\n\n"
            "| # | 缺口 | 现状 | 依赖 / 卡点 | 验收标准 | 估算 |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| C1 | ✅ 已完成 | 已完成，含 `a|b` 代码竖线 | — | 已验收 | ✅ |\n\n"
            "## 4. P3：示例\n\n"
            "| # | 缺口 | 说明 |\n"
            "| --- | --- | --- |\n"
            "| D1 | 多模态 | 以后再说 |\n\n"
            "## 5. 原项目卫生债（S0）——**已清零**\n\n"
            "E1–E2 全部完成，本表不再列条目。证据分布：见 `docs/reports/2025-01-02-s1.1-foo.md`。\n"
        ),
        "docs/pet-agent-architecture.md": "# 总体方案\n\n见 [BACKLOG](BACKLOG.md)。\n",
        "docs/sdd/pet-agent-sdd.md": (
            "# 软件设计说明\n\n见 [计划](../plans/s1.1-foo.md) 与 [ADR-0001](../adr/0001-foo.md)。\n"
        ),
        "docs/spec/agent-runtime-api.md": (
            "# 规格：示例契约 v1.0\n\n"
            "- 状态：Frozen\n\n"
            "## 9. 变更记录\n\n"
            "| 版本 | 日期 | 变更 |\n"
            "| --- | --- | --- |\n"
            "| v1.0 | 2025-01-02 | 初版 |\n"
        ),
        "docs/adr/0001-foo.md": (
            "# ADR-0001 示例决策\n\n"
            "- 状态：Accepted\n"
            "- 日期：2025-01-02\n"
        ),
        "docs/plans/s1.1-foo.md": (
            "# 计划：S1.1 示例\n\n"
            "验收证据见 `docs/reports/2025-01-02-s1.1-foo.md`。\n"
        ),
        "docs/reports/2025-01-02-s1.1-foo.md": (
            "# 交付报告：S1.1 示例（2025-01-02）\n\n"
            "- 日期：2025-01-02\n"
            "- 批次：S1.1\n\n"
            "关联计划：`docs/plans/s1.1-foo.md`。\n"
        ),
    }


def _write_repo(root: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return _write_repo(tmp_path, _base_files())


def _issues(repo: Path) -> list[Issue]:
    return run_checks(repo / "docs")


def _of(issues: list[Issue], check: str) -> list[Issue]:
    return [issue for issue in issues if issue.check == check]


def _messages(issues: list[Issue]) -> str:
    return "\n".join(str(issue) for issue in issues)


def _edit(path: Path, old: str, new: str) -> None:
    """读-替换-写；old 必须恰好出现一次，避免夹具悄悄没改到。"""
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{old!r} in {path.name} count={text.count(old)}"
    path.write_text(text.replace(old, new), encoding="utf-8")


# ---------------------------------------------------------------------------
# 真实仓库：硬门禁
# ---------------------------------------------------------------------------


def test_real_docs_have_no_issues() -> None:
    issues = run_checks(DOCS_DIR)
    assert issues == [], _messages(issues)


@pytest.mark.parametrize("check", list(CHECKS))
def test_real_docs_check_group_is_clean(check: str) -> None:
    issues = _of(run_checks(DOCS_DIR), check)
    assert issues == [], _messages(issues)


# ---------------------------------------------------------------------------
# 夹具自检 + CLI
# ---------------------------------------------------------------------------


def test_fixture_passes_all_checks(repo: Path) -> None:
    assert _issues(repo) == []


def test_cli_exit_zero_when_clean(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--docs-dir", str(repo / "docs")]) == 0
    assert "OK" in capsys.readouterr().out


def test_cli_exit_one_and_prints_issue(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "docs" / "extra.md").write_text("[坏链](nope.md)\n", encoding="utf-8")
    assert main(["--docs-dir", str(repo / "docs")]) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out
    assert "docs/extra.md:1" in out
    assert "nope.md" in out


# ---------------------------------------------------------------------------
# links
# ---------------------------------------------------------------------------


def test_broken_relative_link_and_image(repo: Path) -> None:
    (repo / "docs" / "extra.md").write_text(
        "# 附\n\n[坏链](missing-plan.md)\n![缺图](assets/missing.png)\n", encoding="utf-8"
    )
    issues = _of(_issues(repo), "links")
    assert [issue.where for issue in issues] == ["docs/extra.md:3", "docs/extra.md:4"]
    assert "missing-plan.md" in issues[0].message
    assert "assets/missing.png" in issues[1].message


def test_links_in_fences_inline_code_and_external_targets_are_ignored(repo: Path) -> None:
    (repo / "docs" / "extra.md").write_text(
        "# 附\n\n"
        "```md\n[围栏内](fenced-missing.md)\n```\n\n"
        "`[行内](inline-missing.md)`\n\n"
        "见 [外链](https://example.com/x)、[锚](#part)、[邮件](mailto:a@b.c)、[本页](#top)。\n\n"
        "相对链接正常：[README](../README.md)。\n",
        encoding="utf-8",
    )
    assert _issues(repo) == []


# ---------------------------------------------------------------------------
# index
# ---------------------------------------------------------------------------


def test_unlisted_plan_is_reported(repo: Path) -> None:
    (repo / "docs" / "plans" / "s1.2-new.md").write_text("# 计划：S1.2 新计划\n", encoding="utf-8")
    issues = _of(_issues(repo), "index")
    assert len(issues) == 1
    assert "未收录" in issues[0].message
    assert "docs/plans/s1.2-new.md" in issues[0].message


def test_unlisted_report_is_reported(repo: Path) -> None:
    (repo / "docs" / "reports" / "2025-01-03-s1.2-new.md").write_text(
        "# 交付报告：S1.2 新报告（2025-01-03）\n\n- 日期：2025-01-03\n", encoding="utf-8"
    )
    issues = _of(_issues(repo), "index")
    assert len(issues) == 1
    assert "未收录" in issues[0].message
    assert "docs/reports/2025-01-03-s1.2-new.md" in issues[0].message


def test_duplicate_index_row_is_reported(repo: Path) -> None:
    readme = repo / "docs" / "README.md"
    row = "| [plans/s1.1-foo.md](plans/s1.1-foo.md) | S1.1 示例计划 | 已完成 |"
    _edit(readme, row, row + "\n" + row)
    issues = _of(_issues(repo), "index")
    assert any("重复收录" in issue.message for issue in issues)


def test_index_link_in_wrong_directory_is_reported(repo: Path) -> None:
    readme = repo / "docs" / "README.md"
    _edit(
        readme,
        "| [plans/s1.1-foo.md](plans/s1.1-foo.md) | S1.1 示例计划 | 已完成 |",
        "| [reports/2025-01-02-s1.1-foo.md](reports/2025-01-02-s1.1-foo.md) | S1.1 示例计划 | 已完成 |",
    )
    issues = _of(_issues(repo), "index")
    text = _messages(issues)
    assert "不在 docs/plans/ 下" in text
    assert "未收录" in text
    assert "docs/plans/s1.1-foo.md" in text


# ---------------------------------------------------------------------------
# metadata
# ---------------------------------------------------------------------------


def test_spec_version_must_agree_across_h1_table_and_changelog(repo: Path) -> None:
    _edit(repo / "docs" / "spec" / "agent-runtime-api.md", "示例契约 v1.0", "示例契约 v1.1")
    issues = _of(_issues(repo), "metadata")
    text = _messages(issues)
    assert "H1 版本 v1.1 不是变更记录最新版本 v1.0" in text
    assert "变更记录最后一行是 v1.0，不是 H1 版本 v1.1" in text
    assert "SPEC 表版本 v1.0 与 H1 的 v1.1 不一致" in text


def test_plan_and_report_s1_numbers_must_match_filenames(repo: Path) -> None:
    readme = repo / "docs" / "README.md"
    _edit(readme, "| S1.1 示例计划 | 已完成 |", "| S1.2 示例计划 | 已完成 |")
    _edit(readme, "| S1.1 示例交付 | 通过 |", "| S1.3 示例交付 | 通过 |")
    issues = _of(_issues(repo), "metadata")
    text = _messages(issues)
    assert "PLAN 表描述的 S1 号 S1.2 与文件名 S1.1 不一致" in text
    assert "REPORT 表描述的 S1 号 S1.3 与文件名 S1.1 不一致" in text


def test_adr_h1_number_must_match_filename(repo: Path) -> None:
    _edit(repo / "docs" / "adr" / "0001-foo.md", "# ADR-0001 示例决策", "# ADR-0002 示例决策")
    issues = _of(_issues(repo), "metadata")
    assert any("H1 编号 ADR-0002 与文件名编号 0001 不一致" in issue.message for issue in issues)


def test_adr_status_must_match_table(repo: Path) -> None:
    _edit(repo / "docs" / "adr" / "0001-foo.md", "- 状态：Accepted", "- 状态：Superseded by ADR-0002")
    issues = _of(_issues(repo), "metadata")
    assert any(
        "ADR 表状态「Accepted」与文件状态「Superseded by ADR-0002」不一致" in issue.message for issue in issues
    )


def test_report_date_line_must_match_filename(repo: Path) -> None:
    _edit(repo / "docs" / "reports" / "2025-01-02-s1.1-foo.md", "- 日期：2025-01-02", "- 日期：2025-01-03")
    issues = _of(_issues(repo), "metadata")
    assert any("与文件名日期 2025-01-02 不一致" in issue.message for issue in issues)


def test_report_h1_date_must_match_filename(repo: Path) -> None:
    _edit(
        repo / "docs" / "reports" / "2025-01-02-s1.1-foo.md",
        "# 交付报告：S1.1 示例（2025-01-02）",
        "# 交付报告：S1.1 示例（2025-01-03）",
    )
    issues = _of(_issues(repo), "metadata")
    assert any("标题里的日期 2025-01-03 与文件名日期 2025-01-02 不一致" in issue.message for issue in issues)


# ---------------------------------------------------------------------------
# citations
# ---------------------------------------------------------------------------


def test_dangling_backtick_citation_is_reported(repo: Path) -> None:
    plan = repo / "docs" / "plans" / "s1.1-foo.md"
    plan.write_text(
        plan.read_text(encoding="utf-8") + "\n另见 `docs/reports/2025-01-02-missing.md`。\n",
        encoding="utf-8",
    )
    issues = _of(_issues(repo), "citations")
    assert len(issues) == 1
    assert issues[0].where.startswith("docs/plans/s1.1-foo.md:")
    assert "docs/reports/2025-01-02-missing.md" in issues[0].message


def test_wildcards_and_plain_paths_are_not_citations(repo: Path) -> None:
    (repo / "docs" / "extra.md").write_text(
        "# 附\n\n"
        "```\n`docs/reports/in-fence-missing.md`\n```\n\n"
        "通配示例 `docs/reports/*.md`；普通正文 docs/reports/also-missing.md。\n",
        encoding="utf-8",
    )
    assert _issues(repo) == []


def test_backtick_citation_with_line_suffix_checks_base_path(repo: Path) -> None:
    # `docs/...md:14` 是报告里常见的行号引用：去掉尾部行号后按基础路径判断是否存在。
    plan = repo / "docs" / "plans" / "s1.1-foo.md"
    plan.write_text(
        plan.read_text(encoding="utf-8") + "\n另见 `docs/reports/2025-01-02-s1.1-foo.md:3`。\n",
        encoding="utf-8",
    )
    assert _of(_issues(repo), "citations") == []

    plan.write_text(
        plan.read_text(encoding="utf-8") + "\n另见 `docs/reports/2025-01-02-missing.md:12-18`。\n",
        encoding="utf-8",
    )
    issues = _of(_issues(repo), "citations")
    assert len(issues) == 1
    assert "docs/reports/2025-01-02-missing.md" in issues[0].message
    assert ":12-18" not in issues[0].message


# ---------------------------------------------------------------------------
# backlog
# ---------------------------------------------------------------------------


def test_backlog_declared_count_mismatch(repo: Path) -> None:
    _edit(repo / "docs" / "BACKLOG.md", "P3 1 条（剩 1 条 D1）", "P3 2 条（剩 1 条 D1）")
    issues = _of(_issues(repo), "backlog")
    assert any("统计块写 P3 2 条，但 P3 表实际 1 条" in issue.message for issue in issues)


def test_backlog_remaining_names_mismatch(repo: Path) -> None:
    _edit(repo / "docs" / "BACKLOG.md", "P3 1 条（剩 1 条 D1）", "P3 1 条（剩 1 条 D9）")
    issues = _of(_issues(repo), "backlog")
    assert any("P3 统计块列的未完成名单 D9 与表里的未完成名单 D1 不一致" in issue.message for issue in issues)


def test_backlog_done_marker_toggle_breaks_counts_summary_and_readme(repo: Path) -> None:
    _edit(
        repo / "docs" / "BACKLOG.md",
        "| B1 | **待办** | 未做 | — | 待验收 | 1 天 |",
        "| B1 | ✅ 已交付 | 未做 | — | 待验收 | 1 天 |",
    )
    all_issues = _issues(repo)
    backlog_text = _messages(_of(all_issues, "backlog"))
    assert "P1 统计块写「剩 1 条」，表里实际剩 0 条（无）" in backlog_text
    assert "汇总写剩余 2 条，表里实际未完成 1 条（D1）" in backlog_text
    readme_text = _messages(_of(all_issues, "readme-summary"))
    assert "摘要写 P1 剩 1 条，BACKLOG 表实际 P1 未完成 0 条" in readme_text
    assert "摘要写当前剩 2 条，BACKLOG 表实际未完成 1 条（D1）" in readme_text


def test_backlog_arithmetic_must_account_for_all_rows(repo: Path) -> None:
    _edit(repo / "docs" / "BACKLOG.md", "原计划 5 条 + 新增 C1", "原计划 4 条 + 新增 C1")
    issues = _of(_issues(repo), "backlog")
    assert any(
        "原计划 4 条 + 新增 1 条 - 已清卫生债 2 条 = 3，但 P0–P3 表共 4 条" in issue.message for issue in issues
    )


def test_backlog_added_ids_must_exist_in_tables(repo: Path) -> None:
    _edit(repo / "docs" / "BACKLOG.md", "原计划 5 条 + 新增 C1", "原计划 4 条 + 新增 C1、C9")
    issues = _of(_issues(repo), "backlog")
    assert any("「新增」里的 C9 在 P0–P3 表中不存在" in issue.message for issue in issues)


# ---------------------------------------------------------------------------
# readme-summary / root-readme-summary
# ---------------------------------------------------------------------------


def test_readme_summary_counts_must_match_backlog_tables(repo: Path) -> None:
    _edit(repo / "docs" / "README.md", "P3 1 条 / 原项目卫生债", "P3 2 条 / 原项目卫生债")
    issues = _of(_issues(repo), "readme-summary")
    assert any("摘要写 P3 2 条，BACKLOG 表实际 P3 1 条" in issue.message for issue in issues), _messages(issues)


def test_readme_summary_remaining_and_debt_range(repo: Path) -> None:
    readme = repo / "docs" / "README.md"
    _edit(readme, "当前剩 2 条（P1 1 + P2 0 + P3 1", "当前剩 3 条（P1 1 + P2 0 + P3 1")
    _edit(readme, "（E1–E2 已修）", "（E1–E3 已修）")
    issues = _of(_issues(repo), "readme-summary")
    text = _messages(issues)
    assert "摘要写当前剩 3 条，BACKLOG 表实际未完成 2 条" in text
    assert "摘要写 E1–E3 已修，但 BACKLOG §5 写 E1–E2 全部完成" in text


def test_root_readme_rollup_arithmetic_and_names(repo: Path) -> None:
    readme = repo / "README.md"
    _edit(readme, "原 5 条 + 新增 C1", "原 4 条 + 新增 C1")
    _edit(readme, "剩 2 条：B1、D1", "剩 2 条：B1")
    issues = _of(_issues(repo), "root-readme-summary")
    text = _messages(issues)
    assert "原 4 条 + 新增 1 条 - 已清卫生债 2 条 = 3，但 BACKLOG P0–P3 表共 4 条" in text
    assert "未完成名单 B1 与 BACKLOG 表 B1、D1 不一致" in text


def test_root_readme_added_list_must_match_backlog_stats(repo: Path) -> None:
    _edit(repo / "README.md", "原 5 条 + 新增 C1", "原 5 条 + 新增 C10")
    issues = _of(_issues(repo), "root-readme-summary")
    assert any("「新增」名单 C10 与 BACKLOG 统计行的 C1 不一致" in issue.message for issue in issues)


# ---------------------------------------------------------------------------
# S1.62：BACKLOG 表列数 / SPEC 变更记录版本唯一且严格递增
# ---------------------------------------------------------------------------


def test_backlog_row_with_more_columns_than_header_is_reported(repo: Path) -> None:
    _edit(
        repo / "docs" / "BACKLOG.md",
        "| D1 | 多模态 | 以后再说 |",
        "| D1 | 多模态 | 以后再说 | 多一列 |",
    )
    text = _messages(_of(_issues(repo), "backlog"))
    assert "P3 表第" in text and "行有 4 列，表头是 3 列" in text, text


def test_backlog_row_with_fewer_columns_than_header_is_reported(repo: Path) -> None:
    _edit(repo / "docs" / "BACKLOG.md", "| D1 | 多模态 | 以后再说 |", "| D1 | 多模态 |")
    text = _messages(_of(_issues(repo), "backlog"))
    assert "P3 表第" in text and "行有 2 列，表头是 3 列" in text, text


def test_spec_changelog_duplicate_version_is_reported(repo: Path) -> None:
    spec = repo / "docs" / "spec" / "agent-runtime-api.md"
    spec.write_text(spec.read_text(encoding="utf-8") + "| v1.0 | 2025-01-03 | 重复 |\n", encoding="utf-8")
    text = _messages(_of(_issues(repo), "metadata"))
    assert "变更记录版本 v1.0 重复出现（第 9、10 行）" in text, text
    assert "变更记录版本未严格递增：第 9 行 v1.0 后出现 v1.0" in text, text


def test_spec_changelog_versions_must_strictly_increase(repo: Path) -> None:
    spec = repo / "docs" / "spec" / "agent-runtime-api.md"
    spec.write_text(spec.read_text(encoding="utf-8") + "| v0.9 | 2025-01-03 | 回退 |\n", encoding="utf-8")
    text = _messages(_of(_issues(repo), "metadata"))
    assert "变更记录版本未严格递增：第 9 行 v1.0 后出现 v0.9" in text, text
