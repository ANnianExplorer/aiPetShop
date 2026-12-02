# ADR-0010 熔断状态跨副本共享：Redis + fail-open，默认仍为内存

- 状态：Accepted
- 日期：2026-12-02
- 决策人：架构（本轮）
- 计划：[s1.48-cross-replica-circuit.md](../plans/s1.48-cross-replica-circuit.md)
- 报告：[2026-12-02-s1.48-cross-replica-circuit.md](../reports/2026-12-02-s1.48-cross-replica-circuit.md)

## 背景

`CircuitBreaker` 从 S1.8 起就是进程内状态：每个副本各自计数、各自跳闸。单副本没问题，
多副本时会出现「A 已经对下游连续失败跳闸，B 还在继续打」——B 的请求继续排队等超时，
熔断只保护了 A 这一半流量。B2 的多副本表里这一项一直标 ❌，`circuit.py` 的注释也引用了
一个尚不存在的 ADR-0010。本轮把状态搬进 Redis，同时补上这份决策记录。

## 选项

| 选项 | 收益 | 代价 |
| --- | --- | --- |
| A. 保持进程内，副本各自熔断 | 零改动、零网络开销 | 多副本下保护减半；B2 无法收尾 |
| B. 状态写 MySQL 行 | 与业务数据同库，便于审计 | 每次调用前写库，热点行；TTL/清理要自己做 |
| C. 状态写 Redis 键（TTL 驱动） | 已有依赖；原子操作；TTL 天然表达冷却期 | 多一次网络往返；Redis 故障要定策略 |
| D. Redis + 本地影子熔断 | Redis 抖动时仍有单机保护 | 两个状态源会互相打架，实现和排障都翻倍 |

## 决定

采用 **C**：

1. 新增 `RedisCircuitBreaker`，键 `agent:cb:{name}:{fail|open|tripped|probe|trips}`：
   - `open` 的 TTL = 冷却期，到期即半开，不需要定时任务；
   - `probe` 用 `SET NX PX` 抢占跨副本唯一探测名额，进程崩溃时租约自动过期；
   - `trips` 只在 `SET open NX` 成功时 +1，避免并发跳闸重复计数；
   - 普通成功只 `DEL fail`；只有持 `probe` 租约的探测成功才 `DEL open/tripped`，避免在途请求成功后把别的副本刚打开的熔断抹掉。
2. `CIRCUIT_BACKEND` 默认 `memory`：单副本部署、全部既有测试和本地开发行为不变；
   多副本部署显式设 `redis`，与 `REDIS_URL` 共用连接配置。
3. **Redis 故障时 fail-open**：`ensure_allowed` 放行、`record_*` 只告警，`/readyz` 显示
   `circuit:* = unknown` 但不把副本摘流量。理由与 `RedisRateLimiter` 一致：配额/熔断
   设施故障不能升级成全站不可用；这条路径由监控和日志兜底，不做本地影子熔断（选项 D）。
4. 失败计数键 `fail` 带 600s TTL：与内存实现「成功才清零」不同，低频历史失败会自然过期，
   避免跨副本长期运行后一次失败就误跳闸。这是有意的语义差异。
5. 熔断器接口统一改为 async（Redis 需要 IO）；内存实现方法体内无 await，行为不变。
   `/readyz` 改为 `await breaker.snapshot()`。

## 后果

**变好**：任一副本打开熔断，其他副本立即快速失败；冷却后跨副本只放一个探测；恢复后所有副本
一起关闭；`/readyz` 能反映共享状态。

**变差**：每次 LLM/后端调用前多一次 Redis 往返（本地通常 <1ms）；Redis 故障时熔断退化为
不生效；探测租约过期最坏多放一个探测（可接受，不引入分布式锁续租）。

**不做的事**：不把熔断器做成强一致分布式锁；不接管理端可视化；不移除内存实现（默认路径）。

## 验证方式

- `tests/test_circuit_shared.py`：假 Redis 覆盖跨副本跳闸、单探测、成功关闭、失败重开、
  并发只记一次 trips、401 不计数、Redis 故障 fail-open；
- 真 Redis 集成用例（`PET_AGENT_TEST_REDIS_URL`）：
  1. 两个 `RedisCircuitBreaker` 共享状态；
  2. 两个 `create_app` 的 `/readyz` 联动——A 跳闸后 B 返回 503 且 `circuit:llm = open`；
- 现有 `tests/test_circuit.py` 全部改为 await 后不回归；`ruff check app tests` 全绿。
