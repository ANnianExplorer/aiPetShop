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
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.assertFalse;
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
    private static final Pattern DROP_INDEX = Pattern.compile(
            "(?is)\\bDROP\\s+(?:KEY|INDEX)\\s+`?(\\w+)`?");
    private static final Pattern CANONICAL_COLLATION = Pattern.compile(
            "(?i)\\bCOLLATE\\s*=\\s*utf8mb4_unicode_ci\\b");
    private static final Pattern FORBIDDEN_COLLATION = Pattern.compile(
            "(?i)\\butf8mb4_0900_ai_ci\\b");
    private static final Pattern CONVERT_TABLE = Pattern.compile(
            "(?is)^ALTER\\s+TABLE\\s+`?(\\w+)`?\\s+CONVERT\\s+TO\\s+CHARACTER\\s+SET\\s+utf8mb4\\s+"
                    + "COLLATE\\s+utf8mb4_unicode_ci$");
    private static final Set<String> LEGACY_MIXED_TABLES = new TreeSet<>(List.of(
            "notification_read", "sensitive_word", "violation_record", "doc_file", "doc_chunk"));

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

    private static List<Path> allSqlFiles() throws IOException {
        List<Path> files = new ArrayList<>();
        files.add(SQL_DIR.resolve("init.sql"));
        files.addAll(migrations());
        return files;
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

    private static boolean startsWithAlterTable(String statement) {
        return statement.replaceAll("\\s+", " ").trim()
                .toUpperCase(Locale.ROOT).startsWith("ALTER TABLE");
    }

    /**
     * v2.25 幂等守卫的纯字符串判定：可执行 SQL 必须查 information_schema.COLUMNS 判断
     * error_code 是否存在，并用 PREPARE / EXECUTE / DEALLOCATE PREPARE 执行动态 DDL；
     * 同时 statements() 里不得再有顶层 ALTER TABLE（否则重放仍会撞 1060）。
     * 注释里的关键词不算数——「旧脚本 + 注释写满关键词」的负控也会失败。
     */
    private static boolean isReplayableErrorCodeMigration(String sql) {
        String executable = sql.replaceAll("(?m)--.*$", "");
        boolean probesColumn = Pattern.compile("(?i)\\binformation_schema\\.columns\\b").matcher(executable).find()
                && Pattern.compile("(?i)\\bCOLUMN_NAME\\s*=\\s*'error_code'").matcher(executable).find()
                && Pattern.compile("(?i)\\bTABLE_NAME\\s*=\\s*'agent_run'").matcher(executable).find()
                && Pattern.compile("(?i)\\bTABLE_SCHEMA\\s*=\\s*DATABASE\\s*\\(\\s*\\)").matcher(executable).find();
        boolean dynamicDdl = Pattern.compile("(?is)\\bPREPARE\\s+\\w+\\s+FROM\\b").matcher(executable).find()
                && Pattern.compile("(?is)\\bEXECUTE\\s+\\w+\\b").matcher(executable).find()
                && Pattern.compile("(?is)\\bDEALLOCATE\\s+PREPARE\\s+\\w+\\b").matcher(executable).find();
        boolean addsExpectedColumn = Pattern.compile(
                        "(?is)\\bADD\\s+COLUMN\\s+`?error_code`?\\s+VARCHAR\\s*\\(\\s*64\\s*\\)\\s+NULL\\b")
                .matcher(executable).find()
                && Pattern.compile("(?is)\\bAFTER\\s+`?error`?\\b").matcher(executable).find();
        boolean hasNoopFallback = Pattern.compile("(?is)'DO\\s+0'").matcher(executable).find();
        boolean noTopLevelAlter = statements(sql).stream().noneMatch(SqlSchemaConsistencyTest::startsWithAlterTable);
        return probesColumn && dynamicDdl && addsExpectedColumn && hasNoopFallback && noTopLevelAlter;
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

    /** 被后续迁移 DROP 掉的索引：init.sql 应反映最终 schema，不再包含它们。 */
    private static Set<String> droppedIndexes() throws IOException {
        Set<String> dropped = new TreeSet<>();
        for (Path migration : migrations()) {
            for (String statement : statements(read(migration))) {
                Matcher alter = ALTER_TABLE.matcher(statement);
                if (!alter.find()) {
                    continue;
                }
                Matcher drop = DROP_INDEX.matcher(alter.group(2));
                while (drop.find()) {
                    dropped.add(drop.group(1));
                }
            }
        }
        return dropped;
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
    @DisplayName("init.sql 包含迁移脚本 ADD COLUMN 与未被后续 DROP 的 ADD KEY 的全部对象")
    void initContainsAllMigratedColumnsAndIndexes() throws IOException {
        Map<String, String> initTables = parseCreateTables(read(SQL_DIR.resolve("init.sql")));
        Set<String> dropped = droppedIndexes();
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
                    String name = index.group(1);
                    if (dropped.contains(name)) {
                        continue;
                    }
                    if (!containsIdentifier(block, name)) {
                        missing.add(migration.getFileName() + " -> " + table + " 索引 " + name);
                    }
                }
            }
        }
        assertTrue(missing.isEmpty(), "init.sql 缺少迁移脚本新增的列/索引: " + missing);
    }

    @Test
    @DisplayName("memory_episode 幂等键为 (user_id, source_message_id, kind, source_index)，旧键已移除")
    void episodeIdempotencyKeyIncludesSourceIndex() throws IOException {
        String table = parseCreateTables(read(SQL_DIR.resolve("init.sql"))).get("memory_episode");
        assertTrue(table != null, "init.sql 缺少 memory_episode");
        assertTrue(containsIdentifier(table, "source_index"),
                "init.sql 的 memory_episode 缺少 source_index 列");
        assertTrue(containsIdentifier(table, "uk_source_message_kind_index"),
                "init.sql 的 memory_episode 缺少 uk_source_message_kind_index");
        assertTrue(Pattern.compile(
                        "(?is)UNIQUE\\s+KEY\\s+`?uk_source_message_kind_index`?\\s*"
                                + "\\(\\s*`?user_id`?\\s*,\\s*`?source_message_id`?\\s*,"
                                + "\\s*`?kind`?\\s*,\\s*`?source_index`?\\s*\\)")
                        .matcher(table).find(),
                "uk_source_message_kind_index 必须覆盖 (user_id, source_message_id, kind, source_index) 四列");
        assertTrue(!containsIdentifier(table, "uk_source_message"),
                "init.sql 不应再保留旧的 (user_id, source_message_id) 唯一键，否则同消息多 kind 会被拦");
        assertTrue(!containsIdentifier(table, "uk_source_message_kind"),
                "init.sql 不应再保留 v2.23 的三列唯一键，否则同消息同 kind 的多次发生会被拦");

        Path migration = SQL_DIR.resolve("v2.23-agent-episode-multi.sql");
        assertTrue(Files.isRegularFile(migration), "缺少 v2.23-agent-episode-multi.sql");
        String sql = read(migration);
        boolean dropsOldKey = statements(sql).stream()
                .anyMatch(statement -> Pattern.compile("(?i)DROP\\s+(?:INDEX|KEY)\\s+`?uk_source_message`?\\b")
                        .matcher(statement).find());
        assertTrue(dropsOldKey, "v2.23 必须 DROP 旧唯一键 uk_source_message");
        assertTrue(Pattern.compile(
                        "(?is)ADD\\s+UNIQUE\\s+KEY\\s+`?uk_source_message_kind`?\\s*"
                                + "\\(\\s*`?user_id`?\\s*,\\s*`?source_message_id`?\\s*,\\s*`?kind`?\\s*\\)")
                        .matcher(sql).find(),
                "v2.23 必须 ADD UNIQUE KEY uk_source_message_kind (user_id, source_message_id, kind)");

        Path sourceIndexMigration = SQL_DIR.resolve("v2.24-agent-episode-source-index.sql");
        assertTrue(Files.isRegularFile(sourceIndexMigration),
                "缺少 v2.24-agent-episode-source-index.sql");
        String sourceIndexSql = read(sourceIndexMigration);
        boolean addsSourceIndex = statements(sourceIndexSql).stream()
                .anyMatch(statement -> Pattern.compile(
                                "(?is)\\bADD\\s+COLUMN\\s+`?source_index`?\\b")
                        .matcher(statement).find());
        assertTrue(addsSourceIndex, "v2.24 必须 ADD COLUMN source_index");
        boolean dropsKindKey = statements(sourceIndexSql).stream()
                .anyMatch(statement -> Pattern.compile(
                                "(?i)\\bDROP\\s+(?:INDEX|KEY)\\s+`?uk_source_message_kind`?\\b")
                        .matcher(statement).find());
        assertTrue(dropsKindKey, "v2.24 必须 DROP v2.23 的旧唯一键 uk_source_message_kind");
        assertTrue(Pattern.compile(
                        "(?is)ADD\\s+UNIQUE\\s+KEY\\s+`?uk_source_message_kind_index`?\\s*"
                                + "\\(\\s*`?user_id`?\\s*,\\s*`?source_message_id`?\\s*,"
                                + "\\s*`?kind`?\\s*,\\s*`?source_index`?\\s*\\)")
                        .matcher(sourceIndexSql).find(),
                "v2.24 必须 ADD UNIQUE KEY uk_source_message_kind_index "
                        + "(user_id, source_message_id, kind, source_index)");
    }

    @Test
    @DisplayName("init.sql 的建表数量与合并后的 schema 一致（30 张）")
    void initTableCountMatchesConsolidatedSchema() throws IOException {
        int count = parseCreateTables(read(SQL_DIR.resolve("init.sql"))).size();
        assertTrue(count == 30, "init.sql 建表数=" + count + "，期望 30；新增迁移后请同步 init.sql 与本断言");
    }

    @Test
    @DisplayName("v2.25 给 agent_run 增加 error_code 并已合并进 init.sql")
    void agentRunHasErrorCode() throws IOException {
        Path migration = SQL_DIR.resolve("v2.25-agent-run-error-code.sql");
        assertTrue(Files.isRegularFile(migration), "缺少 v2.25-agent-run-error-code.sql");
        String sql = read(migration);
        boolean addsErrorCode = statements(sql).stream()
                .anyMatch(statement -> Pattern.compile("(?is)\\bADD\\s+COLUMN\\s+`?error_code`?\\b")
                        .matcher(statement).find());
        assertTrue(addsErrorCode, "v2.25 必须 ADD COLUMN error_code");
        String table = parseCreateTables(read(SQL_DIR.resolve("init.sql"))).get("agent_run");
        assertTrue(table != null, "init.sql 缺少 agent_run");
        assertTrue(containsIdentifier(table, "error_code"),
                "init.sql 的 agent_run 缺少 error_code 列");
    }

    @Test
    @DisplayName("v2.25 可重放：information_schema 探测 + 动态 DDL，不再有顶层 ALTER TABLE")
    void v225ErrorCodeMigrationIsReplayable() throws IOException {
        Path migration = SQL_DIR.resolve("v2.25-agent-run-error-code.sql");
        assertTrue(Files.isRegularFile(migration), "缺少 v2.25-agent-run-error-code.sql");
        String sql = read(migration);

        assertTrue(Pattern.compile("(?i)\\binformation_schema\\.columns\\b").matcher(sql).find(),
                "v2.25 必须先查 information_schema.COLUMNS 判断 error_code 是否已存在");
        assertTrue(Pattern.compile("(?i)\\bCOLUMN_NAME\\s*=\\s*'error_code'").matcher(sql).find(),
                "v2.25 必须按 COLUMN_NAME = 'error_code' 判断列是否存在");
        assertTrue(Pattern.compile("(?is)\\bPREPARE\\s+\\w+\\s+FROM\\b").matcher(sql).find(),
                "v2.25 必须用 PREPARE ... FROM 准备动态 DDL");
        assertTrue(Pattern.compile("(?is)\\bEXECUTE\\s+\\w+\\b").matcher(sql).find(),
                "v2.25 必须 EXECUTE 准备好的语句");
        assertTrue(Pattern.compile("(?is)\\bDEALLOCATE\\s+PREPARE\\s+\\w+\\b").matcher(sql).find(),
                "v2.25 必须 DEALLOCATE PREPARE 释放语句");
        List<String> topLevelAlters = statements(sql).stream()
                .filter(SqlSchemaConsistencyTest::startsWithAlterTable)
                .collect(Collectors.toList());
        assertTrue(topLevelAlters.isEmpty(),
                "v2.25 的 statements() 中不得有以 ALTER TABLE 开头的顶层语句（重放会 1060）: " + topLevelAlters);
        assertTrue(isReplayableErrorCodeMigration(sql), "v2.25 动态加列 + no-op 兜底的幂等守卫必须通过");

        // 负控（纯字符串，不改仓库 SQL）：换回 S1.70 的直接 ALTER TABLE ADD COLUMN，守卫必须失败。
        String legacyDirectAlter = "-- v2.25 legacy\n"
                + "ALTER TABLE agent_run\n"
                + "    ADD COLUMN error_code VARCHAR(64) NULL COMMENT '终态错误码' AFTER error;\n";
        assertFalse(isReplayableErrorCodeMigration(legacyDirectAlter),
                "负控失败：直接 ALTER TABLE ADD COLUMN 的旧写法不应通过幂等守卫");
        assertTrue(statements(legacyDirectAlter).stream().anyMatch(SqlSchemaConsistencyTest::startsWithAlterTable),
                "负控失败：旧写法必须被识别出顶层 ALTER TABLE");
        // 负控 2：关键词只塞进注释、实际仍是直接 ALTER TABLE，也必须失败。
        String keywordsOnlyInComments = "-- information_schema.COLUMNS COLUMN_NAME = 'error_code' TABLE_NAME = 'agent_run'\n"
                + "-- PREPARE s FROM @x; EXECUTE s; DEALLOCATE PREPARE s; TABLE_SCHEMA = DATABASE()\n"
                + "-- ADD COLUMN error_code VARCHAR(64) NULL AFTER error 'DO 0'\n"
                + "ALTER TABLE agent_run ADD COLUMN error_code VARCHAR(64) NULL AFTER error;\n";
        assertFalse(isReplayableErrorCodeMigration(keywordsOnlyInComments),
                "负控失败：把关键词塞进注释、实际仍直接 ALTER TABLE 的写法不应通过幂等守卫");
    }

    @Test
    @DisplayName("init.sql 与全部迁移的每个 CREATE TABLE 都显式声明 utf8mb4_unicode_ci")
    void createTablesDeclareCanonicalCollation() throws IOException {
        List<String> missing = new ArrayList<>();
        for (Path file : allSqlFiles()) {
            for (Map.Entry<String, String> entry : parseCreateTables(read(file)).entrySet()) {
                if (!CANONICAL_COLLATION.matcher(entry.getValue()).find()) {
                    missing.add(file.getFileName() + " -> " + entry.getKey());
                }
            }
        }
        assertTrue(missing.isEmpty(),
                "以下建表未显式声明 COLLATE=utf8mb4_unicode_ci（会继承库默认值）: " + missing);
    }

    @Test
    @DisplayName("SQL 语句中不出现 utf8mb4_0900_ai_ci")
    void noForbiddenCollationInSqlStatements() throws IOException {
        List<String> offenders = new ArrayList<>();
        for (Path file : allSqlFiles()) {
            for (String statement : statements(read(file))) {
                if (FORBIDDEN_COLLATION.matcher(statement).find()) {
                    offenders.add(file.getFileName().toString());
                    break;
                }
            }
        }
        assertTrue(offenders.isEmpty(), "SQL 语句仍引用 utf8mb4_0900_ai_ci: " + offenders);
    }

    @Test
    @DisplayName("v2.21 恰好覆盖 5 张历史 collation 混用表")
    void collationUnifyMigrationCoversLegacyTables() throws IOException {
        Path migration = SQL_DIR.resolve("v2.21-collation-unify.sql");
        assertTrue(Files.isRegularFile(migration), "缺少 v2.21-collation-unify.sql");
        Set<String> converted = new TreeSet<>();
        for (String statement : statements(read(migration))) {
            Matcher matcher = CONVERT_TABLE.matcher(statement);
            if (matcher.find()) {
                converted.add(matcher.group(1));
            }
        }
        assertTrue(converted.equals(LEGACY_MIXED_TABLES),
                "v2.21 覆盖表=" + converted + "，期望=" + LEGACY_MIXED_TABLES);
    }
}
