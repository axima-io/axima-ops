# Changelog

## [0.1.0] - 2026-12-24

### Added

Merged the 5 `axima-ops-*` single-module repos into one `axima-ops` repo (one-repo multi-module layout):

- `config`: real config parsing (JSON/TOML/INI/env/YAML) + declarative compliance rules + diff.
- `rotate`: real log rotation by size/lines + gzip + retention + dry-run.
- `retry`: exponential backoff + jitter + three-state circuit breaker + real command retry.
- `sync`: SHA-256 directory incremental sync + plan + apply & verify.
- `prop`: property-based invariant testing with reproducible counterexamples.
- Unified CLI (5 commands), MCP plugin (5 tools), namespace package `axima.<mod>` + top-level shims.
