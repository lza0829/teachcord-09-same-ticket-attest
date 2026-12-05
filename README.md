# 教索 Teachcord

示教录点 → 轨迹回放 → 急停互锁 → 围栏校验核证。

- 前端 http://127.0.0.1:7910
- 接口 http://127.0.0.1:12910

## 航点段 CRC 封印（第 09 题 same-ticket-attest）

单一权威线：CRC 三列（`CRC证号` / `摘要指纹` / `封印态`）钉在 `录点链` 行内，
提交段与封印同一 INSERT、同一事务；无第二张封印表。回放闸与教索核只核证、旁听。

- 验收目录与完整点验链：[`航CRC验收/README.md`](航CRC验收/README.md)
- 一键总闸（题面四测 + 回归单测 + 两脚本）：`bash 航CRC验收/run_验收.sh`
- 题面四测：`backend/tests/test_有封印可放绿.py`、`test_无封印假放红.py`、
  `test_封印砍半回空.py`、`test_抽封印后再放红.py`
- 脚本：`scripts/段提交对撞.py`（真双线程失败闭）、`scripts/CRC封印半写.py`（半写全链）
- 核心模块：`backend/app/modules/wp_crc_gate.py`
- 关键口径：错码 `航点CRC空` / `航CRC半写残` / `航CRC摘要不符` / `段提交对撞` / `邻段封印票串`；
  CRC 证号前缀 `航CRC-`；接缝缝差列禁止进 CRC。
