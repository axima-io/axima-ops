<div align="center"><img src="https://raw.githubusercontent.com/axima-io/.github/main/assets/axima-logo.png" width="100" alt="Axima"></div>

# Axima-OPS · 运维与工程（一仓多模块）

真实可用的配置合规、日志轮转、重试熔断、目录同步、属性测试、本地出站守卫六个模块，共用一套 namespace 打包与 CI。

Six real-world ops modules: config compliance, log rotation, retry/circuit-breaker, dir sync, property testing, and a local outbound egress guard.

## 范围 / Scope

config / rotate / retry / sync / prop / egress，import axima.<module> 使用。

**模块数**：1 ｜ **测试文件**：7 ｜ **逐条 PASS**：74

## 用途与边界 / Use & limits

**可以用来做**：真实配置文件校验、日志轮转、命令退避重试、目录增量同步、函数不变量检验、本地 HTTP 出站守卫（主机白/黑名单 + 密钥/邮箱/手机号检测 + JSONL 审计）。

**不能 / 不适合**：进程内状态不跨进程共享；同步为单向全量扫描；属性测试为有限样本非形式化证明；出站守卫只对主动走代理的程序生效，HTTPS CONNECT 只能做主机级检查（看不到加密内容）。

## 模块清单 / Modules

| 模块 | 测试文件 | 逐条 PASS |
|---|---:|---:|
| `axima-ops` | 7 | 74 |

## 测试数据 / Test data

每个测试测什么、每个数字代表什么、能用来做什么、不能用来做什么，见 [TEST_DATA.md](TEST_DATA.md)。

## 免费 / Free

Axima 全系列完全免费。

## 许可 / License

MIT © 2026 alanchan-io
