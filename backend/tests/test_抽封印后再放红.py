"""点验④：抽封印后再放红（单测覆盖抽封印路径）。

从 wp_crc_ok 完整绿态抽掉某段 CRC 封印列（段行保留），
读 CRC 列回空 → 核证错码「航点CRC空」→ 再次开回放必须红。
抽封印是独立于半写的路径：列直接置 NULL，而不是半截串。
"""
from __future__ import annotations

import sys
from pathlib import Path

后端目录 = Path(__file__).resolve().parents[1]
if str(后端目录) not in sys.path:
    sys.path.insert(0, str(后端目录))

from app.modules import 教索栈, wp_crc_gate  # noqa: E402

抽段 = "WP-段-001"


def test_抽封印前先绿(wp_crc_ok):
    c = wp_crc_ok["c"]
    assert 教索栈.开回放(c)["ok"] is True
    assert wp_crc_gate.核封印(c, 抽段)["有效"] is True


def test_抽封印_列空段还在(wp_crc_ok):
    c = wp_crc_ok["c"]
    r = wp_crc_gate.抽封印(c, 抽段)
    assert r["ok"] is True and r["抽封印"] is True
    col = wp_crc_gate.读CRC列(c, 抽段)
    assert col is not None  # 航点段行仍在
    assert col["CRC证号"] is None and col["摘要指纹"] is None
    assert col["封印态"] == wp_crc_gate.态_无
    assert c.execute("SELECT COUNT(*) FROM 录点链 WHERE 段号=?", (抽段,)).fetchone()[0] == 1


def test_抽封印后核证回空_再放红(wp_crc_ok):
    c = wp_crc_ok["c"]
    # 先开一次绿回放，制造既有放轨/放成账
    assert 教索栈.开回放(c)["ok"] is True
    wp_crc_gate.抽封印(c, 抽段)

    k = wp_crc_gate.核封印(c, 抽段)
    assert k["封印有无"] is False and k["有效"] is False
    assert k["错码"] == "航点CRC空"
    assert wp_crc_gate.读有效CRC(c, 抽段) is None

    再放 = 教索栈.开回放(c)
    assert 再放["ok"] is False
    assert 再放["错码"] == "航点CRC空"
    assert 再放.get("段号") == 抽段
    # 抽封后不得新增放成账（仅抽封前那次绿回放一条）
    assert c.execute("SELECT COUNT(*) FROM 回放账 WHERE 结果='放成'").fetchone()[0] == 1


def test_抽邻段不串_其余段仍有效但整链闭(wp_crc_ok):
    c = wp_crc_ok["c"]
    wp_crc_gate.抽封印(c, 抽段)
    # 邻段 WP-段-002 / 臂乙 WP-段-003 票证不受影响
    assert wp_crc_gate.核封印(c, "WP-段-002")["有效"] is True
    assert wp_crc_gate.核封印(c, "WP-段-003")["有效"] is True
    闸甲 = wp_crc_gate.闸验回放(c, "臂甲")
    assert 闸甲["ok"] is False and 闸甲["段号"] == 抽段 and 闸甲["错码"] == "航点CRC空"


def test_抽封后补封印可恢复绿(wp_crc_ok):
    c = wp_crc_ok["c"]
    wp_crc_gate.抽封印(c, 抽段)
    assert 教索栈.开回放(c)["ok"] is False
    补 = wp_crc_gate.补封印(c, 抽段)
    assert 补["有效"] is True and 补["错码"] == ""
    assert 教索栈.开回放(c)["ok"] is True


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))
