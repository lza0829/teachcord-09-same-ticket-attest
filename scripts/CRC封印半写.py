#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/CRC封印半写.py —— 航点段 CRC 封印现场点验脚本之一（半写全链）。

按现场点验链走完整一圈：
  提交段 → 读 CRC 列 → 导出样张（按段号过滤字节对拍）→ 导出摘要指纹册
  → 半写事务回滚（半写回滚）→ 制造半写并落盘、新连接拉起（禁假齐）
  → 开回放被半写残拒绝（红）→ 邻段封印票禁串 → 抽封印路径再红
  → 补封印修复 → 恢复可放绿。

产物（航CRC验收目录单放）：
  航CRC验收/样张/航点段样张.jsonl      好封印状态样张（段字节+指纹）
  航CRC验收/导出/航CRC指纹册.json       摘要指纹导出
  航CRC验收/运行记录/CRC封印半写.json   逐步判定报告

退出码 0 = 全部步骤符合口径；否则 1。系统 python3 即可运行（仅标准库+项目包）。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

根目录 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(根目录 / "backend"))

_临时数据目录 = Path(tempfile.mkdtemp(prefix="wpcrc-crc半写-"))
os.environ["数据目录"] = str(_临时数据目录)

from app.db import 连接  # noqa: E402
from app.modules import 教索栈, wp_crc_gate  # noqa: E402

验收根 = 根目录 / "航CRC验收"
样张路径 = 验收根 / "样张" / "航点段样张.jsonl"
指纹册路径 = 验收根 / "导出" / "航CRC指纹册.json"
报告路径 = 验收根 / "运行记录" / "CRC封印半写.json"

点验段 = ("WP-段-001", "WP-段-002", "WP-段-003")


def _读样张(p: Path) -> list[dict]:
    return [
        json.loads(ln)
        for ln in p.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]


def main() -> int:
    c = 连接()
    教索栈.初始化(c)
    教索栈.清场归零(c)

    步骤: list[dict] = []

    def 记(名: str, 通过: bool, 详情) -> bool:
        步骤.append({"步骤": 名, "通过": bool(通过), "详情": 详情})
        print(f"  [{'过' if 通过 else '败'}] {名} :: {详情 if isinstance(详情, str) else json.dumps(详情, ensure_ascii=False)[:160]}")
        return bool(通过)

    print("=" * 70)
    print("scripts/CRC封印半写.py · 航点段 CRC 封印半写点验链")
    print("=" * 70)

    # 0) wp_crc_ok 确定性三段（全部走真实提交键+同窗封印）
    好 = wp_crc_gate.夹具_wp_crc_ok(c)
    记("夹具wp_crc_ok三段提交", len(好["段"]) == 3 and all(r["ok"] for r in 好["段"]),
       [f"{r['段号']}:{r['CRC证号']}" for r in 好["段"]])

    # 1) 提交段 → 读 CRC 列（先露 CRC 号）
    col1 = wp_crc_gate.读CRC列(c, "WP-段-001")
    记("提交段后读CRC列_前缀航CRC_指纹64",
       col1["CRC证号"].startswith("航CRC-臂甲-WP-段-001-") and len(col1["摘要指纹"]) == 64,
       {"CRC号": col1["CRC证号"], "摘要指纹": col1["摘要指纹"]})

    # 2) 导出样张（好封印），按段号过滤后字节对拍
    样张路径.parent.mkdir(parents=True, exist_ok=True)
    n = wp_crc_gate.导出样张(c, 样张路径)
    样张行 = _读样张(样张路径)
    对拍 = []
    字节全对 = True
    for 段号 in 点验段:
        hit = [r for r in 样张行 if r["段号"] == 段号]
        if len(hit) != 1:
            字节全对 = False
            对拍.append({"段号": 段号, "过滤命中": len(hit), "字节对拍": False})
            continue
        rec = hit[0]
        应字节 = wp_crc_gate.段规范字节(rec["臂号"], rec["段号"], rec["位姿摘要"], rec["序"])
        同 = rec["段字节"].encode("utf-8") == 应字节
        指纹同 = wp_crc_gate.算摘要指纹(rec["臂号"], rec["段号"], rec["位姿摘要"], rec["序"]) == rec["摘要指纹"]
        字节全对 = 字节全对 and 同 and 指纹同
        对拍.append({"段号": 段号, "过滤命中": 1, "字节对拍": 同, "指纹对拍": 指纹同, "字节长度": rec["字节长度"]})
    记("样张按段号过滤后字节对拍", n == 3 and len(样张行) == 3 and 字节全对, {"行数": n, "对拍": 对拍})

    # 3) 导出摘要指纹册
    指纹册路径.parent.mkdir(parents=True, exist_ok=True)
    m = wp_crc_gate.写指纹册文件(c, 指纹册路径)
    册 = json.loads(指纹册路径.read_text(encoding="utf-8"))
    记("导出摘要指纹册", m == 3 and len(册) == 3 and all(x["封印有无"] for x in 册),
       {"路径": str(指纹册路径.relative_to(根目录)), "段数": m})

    # 4) 半写回滚：事务内砍半但 rollback，原封印必须完好
    rb = wp_crc_gate.半写后回滚(c, "WP-段-001")
    记("半写事务回滚_原封印完好", rb["回滚后有效"] and rb["指纹完整"] and rb["证号完整"], rb)

    # 5) 制造半写并落盘（wp_crc_torn 同款），关闭连接后新连接「拉起」
    半 = wp_crc_gate.模拟半写(c, "WP-段-002")
    c.close()
    c = 连接()  # 模拟服务重启/重新拉起
    k2 = wp_crc_gate.核封印(c, "WP-段-002")
    记("半写封印拉起后判残_读有效CRC回空",
       半["指纹长"] == 32 and (not k2["有效"]) and k2["封印有无"] is False
       and k2["错码"] == "航CRC半写残" and wp_crc_gate.读有效CRC(c, "WP-段-002") is None,
       {"砍半指纹长": 半["指纹长"], "核证错码": k2["错码"], "半截指纹": k2["摘要指纹"]})

    放残 = 教索栈.开回放(c)
    记("半写状态开回放红_禁假齐_无放成账",
       (not 放残["ok"]) and 放残["错码"] == "航CRC半写残" and 放残.get("段号") == "WP-段-002"
       and c.execute("SELECT COUNT(*) FROM 回放账 WHERE 结果='放成'").fetchone()[0] == 0,
       放残)

    # 6) 邻段封印票禁串：拿 WP-段-001 的真票核残段 WP-段-002
    证1 = wp_crc_gate.读CRC列(c, "WP-段-001")["CRC证号"]
    串 = wp_crc_gate.核封印(c, "WP-段-002", 证号=证1)
    记("邻段封印票禁串", 串["有效"] is False and 串["错码"] == "邻段封印票串",
       {"给票段": "WP-段-001", "核段": "WP-段-002", "错码": 串["错码"]})
    k1 = wp_crc_gate.核封印(c, "WP-段-001")
    记("邻段WP-段-001自身票证仍有效", k1["有效"] is True, {"CRC号": k1["CRC证号"]})

    # 7) 抽封印路径：抽掉臂乙 WP-段-003 的封印 → 航点CRC空，臂乙总闸红
    抽 = wp_crc_gate.抽封印(c, "WP-段-003")
    k3 = wp_crc_gate.核封印(c, "WP-段-003")
    闸乙 = wp_crc_gate.闸验回放(c, "臂乙")
    记("抽封印后再放红(航点CRC空)",
       抽["ok"] and k3["错码"] == "航点CRC空" and k3["封印有无"] is False
       and 闸乙["ok"] is False and 闸乙["错码"] == "航点CRC空",
       {"抽": 抽, "核证错码": k3["错码"], "臂乙闸": {"ok": 闸乙["ok"], "错码": 闸乙["错码"]}})

    # 8) 补封印修复半写段与抽封段 → 双臂总闸绿 → 开回放放成
    补2 = wp_crc_gate.补封印(c, "WP-段-002")
    补3 = wp_crc_gate.补封印(c, "WP-段-003")
    闸甲 = wp_crc_gate.闸验回放(c, "臂甲")
    闸乙2 = wp_crc_gate.闸验回放(c, "臂乙")
    放绿 = 教索栈.开回放(c)
    记("补封印后恢复_有封印可放绿",
       补2["有效"] and 补3["有效"] and 闸甲["ok"] and 闸乙2["ok"] and 放绿["ok"] is True,
       {"补002": 补2["错码"] or "有效", "补003": 补3["错码"] or "有效",
        "开回放": {"ok": 放绿["ok"], "轨号": 放绿.get("轨号"), "进度序": 放绿.get("进度序")}})
    c.close()

    全过 = all(s["通过"] for s in 步骤)
    报告 = {
        "脚本": "scripts/CRC封印半写.py",
        "题面": "航点段 CRC 封印半写：砍半回空、拉起禁假齐、抽封再红、邻段不串、字节对拍",
        "时间": datetime.now().isoformat(timespec="seconds"),
        "验收目录": "航CRC验收/",
        "产物": {
            "样张": str(样张路径.relative_to(根目录)),
            "指纹册": str(指纹册路径.relative_to(根目录)),
            "报告": str(报告路径.relative_to(根目录)),
        },
        "步骤": 步骤,
        "全部通过": 全过,
    }
    报告路径.parent.mkdir(parents=True, exist_ok=True)
    报告路径.write_text(json.dumps(报告, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("-" * 70)
    print(f"  点验链判定：{'全部通过 ✅' if 全过 else '存在失败步骤 ❌'}（{len(步骤)} 步）")
    print(f"  报告：{报告路径}")
    print("=" * 70)
    return 0 if 全过 else 1


if __name__ == "__main__":
    raise SystemExit(main())
