"""点验①：无封印假放红。

航点段提交后 CRC 栏空（封印缺口）时，开回放必须失败闭（红），
不得挂「放」轨、不得写「放成」账；错码口径固定为「航点CRC空」。

可直接运行：python -m pytest backend/tests/test_无封印假放红.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

后端目录 = Path(__file__).resolve().parents[1]
if str(后端目录) not in sys.path:
    sys.path.insert(0, str(后端目录))

from app.modules import 教索栈, wp_crc_gate  # noqa: E402


def _插裸段(c, 段号: str = "WP-裸-001", 臂号: str = "臂甲") -> None:
    """模拟缺口：段行已提交，但段侧 CRC 列全空（绕过封印的脏数据/旧段）。"""
    c.execute(
        "INSERT INTO 录点链"
        "(点号,段号,臂号,位姿摘要,序,态,CRC证号,摘要指纹,封印态,封时) "
        "VALUES(?,?,?,?,?,'活',NULL,NULL,'无',NULL)",
        (f"点-{段号}", 段号, 臂号, wp_crc_gate.载荷摘要(f"bare-{段号}"), 1),
    )
    c.commit()


def test_无封印_CRC列空_核证回空(库):
    _插裸段(库)
    列 = wp_crc_gate.读CRC列(库, "WP-裸-001")
    assert 列 is not None
    assert not (列["CRC证号"] or "").strip()
    assert not (列["摘要指纹"] or "").strip()
    k = wp_crc_gate.核封印(库, "WP-裸-001")
    assert k["找到"] is True
    assert k["封印有无"] is False and k["有效"] is False
    assert k["错码"] == wp_crc_gate.错码_无封印 == "航点CRC空"
    assert wp_crc_gate.读有效CRC(库, "WP-裸-001") is None


def test_无封印_开回放假放必须红(库):
    _插裸段(库)
    r = 教索栈.开回放(库)
    assert r["ok"] is False
    assert r["错码"] == "航点CRC空"
    assert r.get("段号") == "WP-裸-001"
    # 失败闭：没有放轨、没有放成账
    assert 库.execute("SELECT COUNT(*) FROM 回放轨 WHERE 态='放'").fetchone()[0] == 0
    assert 库.execute("SELECT COUNT(*) FROM 回放账 WHERE 结果='放成'").fetchone()[0] == 0
    # 教索核同步露出 CRC 未齐
    核 = 教索栈.教索核(库)
    assert 核["航CRC封印齐"] is False
    assert 核["航CRC错码"] == "航点CRC空"
    行 = [x for x in 核["航CRC段册"] if x["段号"] == "WP-裸-001"][0]
    assert set(["臂号", "封印有无", "段号", "摘要指纹"]).issubset(行.keys())
    assert 行["封印有无"] is False


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))
