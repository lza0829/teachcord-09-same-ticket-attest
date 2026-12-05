#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/段提交对撞.py —— 航点段 CRC 封印现场点验脚本之二（对撞）。

场景：真双线程（两个 OS 线程、各自独立 sqlite 连接、Barrier 同时放行）
用同一个段号 WP-对撞-001 提交航点段。段号上有部分唯一索引
（索引_录点链_段号唯一），提交与 CRC 封印在同一 INSERT 同窗完成。

失败闭口径（任一不满足即退出码 1）：
  - 恰好一个线程 ok=True，另一个 ok=False 且错码=段提交对撞；
  - 库内该段号只有 1 行、只有 1 张完整 CRC 证号，无重复封印；
  - 赢家的 CRC 总闸通过（有封印正例可放）。

报告落盘：航CRC验收/运行记录/段提交对撞.json
本脚本只用标准库 + 项目 app 包，系统 python3 即可运行：
  python3 scripts/段提交对撞.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

根目录 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(根目录 / "backend"))

# 独立临时库：脚本绝不读写 backend/data/教索.db
_临时数据目录 = Path(tempfile.mkdtemp(prefix="wpcrc-段提交对撞-"))
os.environ["数据目录"] = str(_临时数据目录)

from app.db import 连接  # noqa: E402
from app.modules import 教索栈, wp_crc_gate  # noqa: E402

报告路径 = 根目录 / "航CRC验收" / "运行记录" / "段提交对撞.json"
段号 = "WP-对撞-001"


def main() -> int:
    c = 连接()
    教索栈.初始化(c)
    教索栈.清场归零(c)
    c.close()

    结果: list[dict] = []
    锁 = threading.Lock()
    屏障 = threading.Barrier(2)

    def 提交(名: str) -> None:
        cc = 连接()  # 每线程独立连接（sqlite 连接不跨线程共享）
        try:
            屏障.wait(timeout=15)  # 尽量同时打在唯一索引上
            r = wp_crc_gate.提交航点段(
                cc,
                段号=段号,
                臂号="臂甲",
                位姿数据=f"collision-{名}",
                序=1,
                点号=f"点-对撞-{名}",
            )
            with 锁:
                结果.append({"线程": 名, **r})
        except Exception as e:  # 对撞路径外的任何异常也按失败闭记录
            with 锁:
                结果.append({"线程": 名, "ok": False, "错码": "线程异常", "详情": repr(e)})
        finally:
            cc.close()

    t1 = threading.Thread(target=提交, args=("T1",), name="段对撞T1")
    t2 = threading.Thread(target=提交, args=("T2",), name="段对撞T2")
    t0 = time.time()
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)
    耗时 = round(time.time() - t0, 3)

    c = 连接()
    段行数 = c.execute("SELECT COUNT(*) FROM 录点链 WHERE 段号=?", (段号,)).fetchone()[0]
    封印行数 = c.execute(
        "SELECT COUNT(*) FROM 录点链 WHERE 段号=? AND CRC证号 IS NOT NULL "
        "AND 摘要指纹 IS NOT NULL AND 封印态='封'",
        (段号,),
    ).fetchone()[0]
    证号列表 = [r[0] for r in c.execute("SELECT CRC证号 FROM 录点链 WHERE 段号=?", (段号,)).fetchall()]
    闸 = wp_crc_gate.闸验回放(c, "臂甲")
    c.close()

    成功 = [r for r in 结果 if r.get("ok")]
    失败 = [r for r in 结果 if not r.get("ok")]
    败码 = sorted({r.get("错码", "") for r in 失败})
    失败闭 = (
        len(结果) == 2
        and len(成功) == 1
        and len(失败) == 1
        and 失败[0].get("错码") == wp_crc_gate.错码_对撞
        and 败码 == [wp_crc_gate.错码_对撞]
        and 段行数 == 1
        and 封印行数 == 1
        and len(证号列表) == 1
        and bool(闸.get("ok"))
    )

    报告 = {
        "脚本": "scripts/段提交对撞.py",
        "题面": "航点段 CRC 封印：真双线程提交对撞须失败闭",
        "时间": datetime.now().isoformat(timespec="seconds"),
        "段号": 段号,
        "并发模型": "2 OS 线程 / 独立连接 / Barrier 同发 / 段号部分唯一索引",
        "耗时秒": 耗时,
        "提交结果": 结果,
        "成功数": len(成功),
        "失败数": len(失败),
        "失败错码": 败码,
        "库内段行数": 段行数,
        "库内完整封印行数": 封印行数,
        "库内证号": 证号列表,
        "赢家CRC总闸": {"ok": 闸.get("ok"), "封印段": 闸.get("封印段"), "错码": 闸.get("错码", "")},
        "失败闭": 失败闭,
    }
    报告路径.parent.mkdir(parents=True, exist_ok=True)
    报告路径.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("=" * 70)
    print("scripts/段提交对撞.py · 真双线程段提交对撞")
    for r in 结果:
        print(f"  [{r.get('线程')}] ok={r.get('ok')} 错码={r.get('错码', '-')} 证号={r.get('CRC证号', '-')}")
    print(f"  库内同段号行={段行数}，完整封印行={封印行数}，证号唯一={len(set(证号列表)) == 1}")
    print(f"  赢家 CRC 总闸 ok={闸.get('ok')} {闸.get('错码', '')}")
    print(f"  失败闭判定：{'通过 ✅（一对撞一败，无重复封印）' if 失败闭 else '不通过 ❌'}")
    print(f"  报告：{报告路径}")
    print("=" * 70)
    return 0 if 失败闭 else 1


if __name__ == "__main__":
    raise SystemExit(main())
