# Axima-OPS · 运维与工程（一仓多模块） — 测试数据说明 / Test Data

> **诚实声明**：以下全部数字来自本大仓各模块 `test_*.py` 实际运行采集，统计口径为「逐条 `[PASS]` 断言数」，非估算、非编造。
> 每个模块列出：测试文件与测试函数（测什么）、实测数字（代表什么）、能用来做什么、不能用来做什么。

## 总览（真实实测）

| 指标 | 实测值 | 含义 |
|---|---:|---|
| 模块数 | 1 | 本大仓合并的原独立仓库数 |
| 测试文件数 | 7 | `test_*.py` 文件总数 |
| 逐条 PASS | 74 | 运行通过的逐条 `[PASS]` 断言数（不含文件末尾汇总行） |

**这些数字能用来做**：
- 判断本大仓合并后各模块测试是否仍全部通过（回归基线）；
- 作为 CI 的通过/失败门槛（全部 `test_*.py` 退出码 0）；
- 量化各模块测试覆盖的断言密度，定位测试薄弱模块。

**这些数字不能用来做（诚实边界）**：
- 不等于代码覆盖率、不等于无 bug、不等于生产可用性；
- `[PASS]` 计数只反映测试脚本自报的断言，不代表第三方审计；
- 随机/数值/性能类数字受 seed、样本量、运行环境（CPU/浏览器）影响，不可跨环境当作绝对基准；
- RT 大仓为 JS/WGSL，无 Python `test_*.py`，数字为 0 不代表「没测试」，而是测试形态不同（见下）。

---

## 逐模块明细

### `axima-ops`

- 测试文件：6 ｜ 逐条 PASS：39

**测什么（测试文件 → 测试函数）**：
- `test_config.py`：`test_parse_json`, `test_parse_toml`, `test_parse_ini_env_yaml`, `test_load_real_file`, `test_dotted_path_and_rules`, `test_bool_not_int`, `test_diff_nested`, `test_rule_from_dict_type_alias`
- `test_integration.py`：`test_cli_plugin`, `test_mcp_plugin`
- `test_prop.py`：`test_commutativity_add`, `test_commutativity_fails_concat`, `test_associativity`, `test_idempotence`, `test_roundtrip`, `test_custom_property`, `test_reproducible_counterexamples`
- `test_retry.py`：`test_backoff_exponential`, `test_backoff_jitter_reproducible`, `test_retry_success_after_failures`, `test_retry_exhausted`, `test_circuit_breaker_states`, `test_circuit_half_open_refail`
- `test_rotate.py`：`test_rotate_by_size`, `test_rotate_by_lines`, `test_no_rotate_below_threshold`, `test_rollover_and_retention`, `test_dry_run`
- `test_sync.py`：`test_file_sha256`, `test_plan_copy_update_delete`, `test_apply_and_verify`, `test_dry_run_no_change`, `test_apply_with_delete`
- `test_egress.py`：`test_scan_and_policy`, `test_audit_log`, `test_proxy_end_to_end`, `test_connect_host_policy`, `test_standalone_cli`（35 条 `[PASS]`）

### `axima-ops-egress`（本地出站守卫）

- 测试文件：1 ｜ 逐条 PASS：35

**测什么**：
- 敏感内容扫描只返回类别计数、不泄露原文；主机策略（deny 精确/通配、allow 白名单、私网/回环/元数据拦截、`allow_private` 放开）；body / header 内密钥与自定义正则命中即拦截，拦截原因不含密钥值；JSONL 审计不存 payload。
- 代理端到端：干净 POST 经代理转发 200 且上游命中一次；含密钥 POST 返回 403、上游不命中、审计记录 allowed→blocked；默认策略经代理访问本机被 403；`CONNECT` 到 deny 主机返回 403；独立 CLI `check` 退出码 0/1。

**实测数字（真实输出）**：
- `[PASS] axima-ops egress: 35 passed, 0 failed`

**能用来做什么**：给任何走本地代理的程序（curl、Agent 工具、MCP 子进程）加一道出站前的主机策略 + 密钥检测 + 审计。
**不能用来做什么**：HTTPS CONNECT 只做主机级检查（看不到加密内容）；不拦截未设置代理的进程；不是 DLP 产品。

---

## 复现方式

```bash
# 在本大仓根目录运行全部 Python 测试
for f in test_*.py modules/*/test_*.py; do [ -f "$f" ] && python "$f"; done
```

> 数字口径：计数每行 `[PASS]`（不含 `all tests passed` 汇总行）。RT 的视觉回归见其 `examples/visual_regression.mjs` 与 Live demo。
