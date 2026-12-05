"""点验③：封印砍半回空。

wp_crc_torn 夹具把 WP-段-002 的 CRC 证号/摘要指纹砍半并置残态（模拟半写落盘）。
重新核证时：半截串不等于重算指纹 → 归一有效 CRC 回空（None），
错码固定「航CRC半写残」；开回放被闸拒绝（红），半写拉起后禁假齐。
邻段 WP-段-001 仍完整，但整链任一段残即失败闭。
"""
from __future__ import annotations

import sys
from pathlib import Path

后端目录 = Path(__file__).resolve().parents[1]
if str(后端目录) not in sys.path:
    sys.path.insert(0, str(后端目录))

from app.modules import 教索栈, wp_crc_gate  # noqa: E402

残段 = "WP-段-002"
好邻段 = "WP-段-001"


def test_wp_crc_torn_夹具确实砍半(wp_crc_torn):
    c = wp_crc_torn["c"]
    assert wp_crc_torn["夹具"] == "wp_crc_torn"
    半 = wp_crc_torn["半写"]
    assert 半["段号"] == 残段
    assert 半["指纹长"] == wp_crc_gate.指纹长度 // 2 == 32
    col = wp_crc_gate.读CRC列(c, 残段)
    assert col["封印态"] == wp_crc_gate.态_残
    assert len(col["摘要指纹"]) == 32
    assert len(col["CRC证号"]) < len(
        wp_crc_gate.造CRC证号(col["臂号"], col["段号"], wp_crc_gate.算摘要指纹(
            col["臂号"], col["段号"], col["位姿摘要"], col["序"]
        ))
    )


def test_砍半后读有效CRC回空且错码半写残(wp_crc_torn):
    c = wp_crc_torn["c"]
    k = wp_crc_gate.核封印(c, 残段)
    assert k["找到"] is True
    assert k["有效"] is False
    assert k["封印有无"] is False  # 半写封印不算有封印 → 回空
    assert k["错码"] == wp_crc_gate.错码_半写 == "航CRC半写残"
    assert wp_crc_gate.读有效CRC(c, 残段) is None
    # 原始列里确实留着半截证据（供现场排查），但闸不认
    raw = wp_crc_gate.读CRC列(c, 残段)
    assert raw["摘要指纹"] and raw["CRC证号"]


def test_砍半拉起后开回放必须红_禁假齐(wp_crc_torn):
    c = wp_crc_torn["c"]
    r = 教索栈.开回放(c)
    assert r["ok"] is False
    assert r["错码"] == "航CRC半写残"
    assert r.get("段号") == 残段
    assert c.execute("SELECT COUNT(*) FROM 回放轨 WHERE 态='放'").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM 回放账 WHERE 结果='放成'").fetchone()[0] == 0
    核 = 教索栈.教索核(c)
    assert 核["航CRC封印齐"] is False
    残行 = [x for x in 核["航CRC段册"] if x["段号"] == 残段][0]
    assert 残行["封印有无"] is False and 残行["核验"] == "航CRC半写残"


def test_邻段好封印不被连坐误判但整链仍闭(wp_crc_torn):
    c = wp_crc_torn["c"]
    # 邻段 WP-段-001 自身票证完整
    k1 = wp_crc_gate.核封印(c, 好邻段)
    assert k1["有效"] is True and k1["错码"] == ""
    # 总闸在残段处失败闭（不是全表放过，也不是误杀好段）
    闸 = wp_crc_gate.闸验回放(c, "臂甲")
    assert 闸["ok"] is False and 闸["错码"] == "航CRC半写残" and 闸["段号"] == 残段


def test_半写事务回滚后原封印完好(库):
    wp_crc_gate.夹具_wp_crc_ok(库)
    r = wp_crc_gate.半写后回滚(库, 好邻段)
    assert r["回滚后有效"] is True
    assert r["指纹完整"] is True and r["证号完整"] is True
    assert wp_crc_gate.核封印(库, 好邻段)["有效"] is True


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))
