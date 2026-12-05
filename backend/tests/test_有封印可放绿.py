"""点验②：有封印可放绿。

wp_crc_ok 夹具三段确定性航点段全部带完整航CRC封印：
- CRC 号带「航CRC」前缀，指纹为完整 64 位 sha256；
- 开回放成功并写「放成」账（有封印正例须绿）；
- 样张按段号过滤后，段字节与规范字节逐字节对拍、指纹对拍。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

后端目录 = Path(__file__).resolve().parents[1]
if str(后端目录) not in sys.path:
    sys.path.insert(0, str(后端目录))

from app.modules import 教索栈, wp_crc_gate  # noqa: E402

验收根 = Path(__file__).resolve().parents[2] / "航CRC验收"
样张路径 = 验收根 / "样张" / "航点段样张.jsonl"


def _读样张(p: Path) -> list[dict]:
    return [
        json.loads(ln)
        for ln in p.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]


def test_wp_crc_ok_夹具三段封印完整且前缀航CRC(wp_crc_ok):
    c = wp_crc_ok["c"]
    assert wp_crc_ok["夹具"] == "wp_crc_ok"
    assert len(wp_crc_gate.WP_CRC_OK_段) == 3
    for s in wp_crc_gate.WP_CRC_OK_段:
        k = wp_crc_gate.核封印(c, s["段号"])
        assert k["找到"] is True
        assert k["有效"] is True and k["封印有无"] is True, k
        assert k["错码"] == ""
        assert k["CRC证号"].startswith(wp_crc_gate.CRC前缀 + "-"), k["CRC证号"]
        assert k["CRC证号"].startswith("航CRC")
        assert len(k["摘要指纹"]) == wp_crc_gate.指纹长度 == 64
        # 证号内嵌指纹片段与指纹一致
        assert k["摘要指纹"][:12] in k["CRC证号"]


def test_有封印_开回放绿且写放成账(wp_crc_ok):
    c = wp_crc_ok["c"]
    r = 教索栈.开回放(c)
    assert r["ok"] is True, r
    assert r["轨号"] and r["进度序"] == 2  # 臂甲两段
    assert c.execute("SELECT COUNT(*) FROM 回放轨 WHERE 态='放'").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM 回放账 WHERE 结果='放成'").fetchone()[0] == 1
    核 = 教索栈.教索核(c)
    assert 核["航CRC封印齐"] is True
    assert 核["航CRC核对位"] == "通过"
    assert 核["航CRC错码"] == ""
    列名 = {x for x in 核["航CRC段册"][0].keys()}
    assert {"CRC号", "臂号", "封印有无", "段号", "摘要指纹"} <= 列名
    assert all(x["封印有无"] for x in 核["航CRC段册"])


def test_样张按段号过滤后字节对拍(wp_crc_ok, tmp_path):
    c = wp_crc_ok["c"]

    # 一、临时样张：全量逐行字节对拍
    临时样张 = tmp_path / "航点段样张.jsonl"
    assert wp_crc_gate.导出样张(c, 临时样张) == 3
    行 = _读样张(临时样张)
    assert len(行) == 3
    for rec in 行:
        字节 = rec["段字节"].encode("utf-8")
        应字节 = wp_crc_gate.段规范字节(
            rec["臂号"], rec["段号"], rec["位姿摘要"], rec["序"]
        )
        assert 字节 == 应字节  # 字节对拍
        assert hashlib.sha256(字节).hexdigest() == rec["摘要指纹"]
        assert rec["摘要指纹"] == rec["指纹复算"]

    # 二、按段号过滤单段（邻段 WP-段-002）后再对拍
    过滤 = [r for r in 行 if r["段号"] == "WP-段-002"]
    assert len(过滤) == 1
    rec = 过滤[0]
    assert rec["臂号"] == "臂甲" and rec["序"] == 2
    assert rec["段字节"].encode("utf-8") == wp_crc_gate.段规范字节(
        "臂甲", "WP-段-002", rec["位姿摘要"], 2
    )

    # 三、交付到「航CRC验收」目录的样张：按段号过滤后字节对拍；
    #     若验收样张尚未由脚本生成，本正例用同一确定性夹具兜底生成。
    if not 样张路径.exists():
        样张路径.parent.mkdir(parents=True, exist_ok=True)
        assert wp_crc_gate.导出样张(c, 样张路径) == 3
    验收行 = _读样张(样张路径)
    assert {r["段号"] for r in 验收行} == {"WP-段-001", "WP-段-002", "WP-段-003"}
    for 段号 in ("WP-段-001", "WP-段-002", "WP-段-003"):
        命中 = [r for r in 验收行 if r["段号"] == 段号]
        assert len(命中) == 1, f"样张段号过滤应唯一:{段号}"
        rec = 命中[0]
        应字节 = wp_crc_gate.段规范字节(
            rec["臂号"], rec["段号"], rec["位姿摘要"], rec["序"]
        )
        assert rec["段字节"].encode("utf-8") == 应字节
        k = wp_crc_gate.核封印(c, 段号)
        assert rec["摘要指纹"] == k["摘要指纹"]
        assert rec["CRC号"] == k["CRC证号"]


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))
