package com.petlumina.backend.sql;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * 初始化脚本与增量迁移的一致性守卫。
 *
 * <p>背景：v2.10–v2.20 的迁移都只改 v2.x 脚本，init.sql 停在 v2.8，
 * 导致全新环境跑完 init.sql 缺少 15 张表。这个测试把「迁移改了什么，
 * init.sql 就必须有什么」变成可执行的约束，防止下一条迁移再次漏合并。</p>
 *
 * <p>它做的是静态文本检查，不替代真机 schema diff；DDL 的列类型、默认值
 * 仍由 docs/reports/2026-12-07-s1.53-init-sql.md 里的临时库对比验证。</p>
 */
class SqlSchemaConsistencyTest {

    private static final Path SQL_DIR = locateSqlDir();
    private static final Pattern CREATE_TABLE = Pattern.compile(
            "(?is)^CREATE\\s+TABLE\\s+(?:IF\\s+NOT\\s+EXISTS\\s+)?`?(\\w+)`?\\s*\\(");
    private static final Pattern ALTER_TABLE = Pattern.compile(
            "(?is)^ALTER\\s+TABLE\\s+`?(\\w+)`?(.*)$");
    private static final Pattern ADD_COLUMN = Pattern.compile(
            "(?is)\\bADD\\s+COLUMN\\s+`?(\\w+)`?");
    private static final Pattern ADD_INDEX = Pattern.compile(
            "(?is)\\bADD\\s+(?:UNIQUE\\s+)?(?:KEY|INDEX)\\s+`?(\\w+)`?");

    private static Path locateSqlDir() {
        Path[] candidates = {Paths.get("sql"), Paths.get("backend", "sql")};
        for (Path candidate : candidates) {
            if (Files.isRegularFile(candidate.resolve("init.sql"))) {
                return candidate;
            }
        }
        throw new IllegalStateException("找不到 sql/init.sql，当前工作目录=" + Paths.get("").toAbsolutePath());
    }

    private static String read(Path path) throws IOException {
        return new String(Files.readAllBytes(path), StandardCharsets.UTF_8);
    }

    private static List<Path> migrations() throws IOException {
        try (Stream<Path> stream = Files.list(SQL_DIR)) {
            return stream
                    .filter(path -> path.getFileName().toString().matches("v2\\..*\\.sql"))
                    .sorted()
                    .collect(Collectors.toList());
        }
    }

    private static List<String> statements(String sql) {
        String withoutComments = sql.replaceAll("(?m)--.*$", "");
        List<String> result = new ArrayList<>();
        for (String raw : withoutComments.split(";")) {
            String statement = raw.trim();
            if (!statement.isEmpty()) {
                result.add(statement);
            }
        }
        return result;
    }

    private static Map<String, String> parseCreateTables(String sql) {
        Map<String, String> tables = new LinkedHashMap<>();
        for (String statement : statements(sql)) {
            Matcher matcher = CREATE_TABLE.matcher(statement);
            if (matcher.find()) {
                tables.put(matcher.group(1), statement);
            }
        }
        return tables;
    }

    private static boolean containsIdentifier(String block, String identifier) {
        return Pattern.compile("(?i)`?" + Pattern.quote(identifier) + "`?\\b")
                .matcher(block)
                .find();
    }

    @Test
    @DisplayName("init.sql 包含迁移脚本创建的全部表")
    void initContainsAllMigratedTables() throws IOException {
        Map<String, String> initTables = parseCreateTables(read(SQL_DIR.resolve("init.sql")));
        List<String> missing = new ArrayList<>();
        for (Path migration : migrations()) {
            for (String table : parseCreateTables(read(migration)).keySet()) {
                if (!initTables.containsKey(table)) {
                    missing.add(migration.getFileName() + " -> " + table);
                }
            }
        }
        assertTrue(missing.isEmpty(), "init.sql 缺少迁移脚本创建的表: " + missing);
    }

    @Test
    @DisplayName("init.sql 包含迁移脚本 ADD COLUMN / ADD KEY 的全部对象")
    void initContainsAllMigratedColumnsAndIndexes() throws IOException {
        Map<String, String> initTables = parseCreateTables(read(SQL_DIR.resolve("init.sql")));
        List<String> missing = new ArrayList<>();
        for (Path migration : migrations()) {
            for (String statement : statements(read(migration))) {
                Matcher alter = ALTER_TABLE.matcher(statement);
                if (!alter.find()) {
                    continue;
                }
                String table = alter.group(1);
                String body = alter.group(2);
                String block = initTables.get(table);
                if (block == null) {
                    missing.add(migration.getFileName() + " -> 表 " + table + " 不存在");
                    continue;
                }
                Matcher column = ADD_COLUMN.matcher(body);
                while (column.find()) {
                    if (!containsIdentifier(block, column.group(1))) {
                        missing.add(migration.getFileName() + " -> " + table + "." + column.group(1));
                    }
                }
                Matcher index = ADD_INDEX.matcher(body);
                while (index.find()) {
                    if (!containsIdentifier(block, index.group(1))) {
                        missing.add(migration.getFileName() + " -> " + table + " 索引 " + index.group(1));
                    }
                }
            }
        }
        assertTrue(missing.isEmpty(), "init.sql 缺少迁移脚本新增的列/索引: " + missing);
    }

    @Test
    @DisplayName("init.sql 的建表数量与合并后的 schema 一致（29 张）")
    void initTableCountMatchesConsolidatedSchema() throws IOException {
        int count = parseCreateTables(read(SQL_DIR.resolve("init.sql"))).size();
        assertTrue(count == 29, "init.sql 建表数=" + count + "，期望 29；新增迁移后请同步 init.sql 与本断言");
    }
}
