"""航CRC 门的补充单测：邻段票禁串、指纹导出、摘要漂移、真双线程对撞、
提交键/开回放键 HTTP 分离、接缝缝差列禁入 CRC。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

后端目录 = Path(__file__).resolve().parents[1]
if str(后端目录) not in sys.path:
    sys.path.insert(0, str(后端目录))

from app.modules import 教索栈, wp_crc_gate  # noqa: E402


def test_邻段封印票禁串(wp_crc_ok):
    c = wp_crc_ok["c"]
    证1 = wp_crc_gate.读CRC列(c, "WP-段-001")["CRC证号"]
    证2 = wp_crc_gate.读CRC列(c, "WP-段-002")["CRC证号"]
    证3 = wp_crc_gate.读CRC列(c, "WP-段-003")["CRC证号"]
    assert len({证1, 证2, 证3}) == 3  # 三段三张票

    # 拿邻段 WP-001 的票去核 WP-002 → 串票红
    k = wp_crc_gate.核封印(c, "WP-段-002", 证号=证1)
    assert k["有效"] is False and k["错码"] == wp_crc_gate.错码_串票
    k = wp_crc_gate.核封印(c, "WP-段-001", 证号=证2)
    assert k["错码"] == wp_crc_gate.错码_串票
    # 本段自己的票核本段 → 绿
    assert wp_crc_gate.核封印(c, "WP-段-001", 证号=证1)["有效"] is True


def test_导出摘要指纹册(wp_crc_ok, tmp_path):
    c = wp_crc_ok["c"]
    册 = wp_crc_gate.导出指纹册(c)
    assert len(册) == 3
    by = {x["段号"]: x for x in 册}
    assert set(by) == {"WP-段-001", "WP-段-002", "WP-段-003"}
    for x in 册:
        assert x["封印有无"] is True
        assert len(x["摘要指纹"]) == 64
        assert x["CRC号"].startswith("航CRC-")
    路径 = tmp_path / "航CRC指纹册.json"
    assert wp_crc_gate.写指纹册文件(c, 路径) == 3
    落盘 = json.loads(路径.read_text(encoding="utf-8"))
    assert isinstance(落盘, list) and len(落盘) == 3
    落盘by = {x["段号"]: x for x in 落盘}
    assert 落盘by["WP-段-001"]["摘要指纹"] == by["WP-段-001"]["摘要指纹"]
    assert 落盘by["WP-段-003"]["CRC号"].startswith("航CRC-臂乙-")


def test_段摘要偶发漂移判不符_不放(wp_crc_ok):
    c = wp_crc_ok["c"]
    # 模拟段摘要漂：载荷摘要被改而封印未重钉
    c.execute("UPDATE 录点链 SET 位姿摘要=? WHERE 段号='WP-段-001'", ("d" * 16,))
    c.commit()
    k = wp_crc_gate.核封印(c, "WP-段-001")
    assert k["有效"] is False
    assert k["错码"] == wp_crc_gate.错码_不符 == "航CRC摘要不符"
    r = 教索栈.开回放(c)
    assert r["ok"] is False and r["错码"] == "航CRC摘要不符"


def test_接缝缝差列禁止进CRC(库):
    # 结构口径：录点链上不存在任何缝/接缝列；规范字节也不含缝差字段。
    列名 = [r[1] for r in 库.execute("PRAGMA table_info(录点链)").fetchall()]
    assert not any("缝" in n or "seam" in n.lower() for n in 列名), 列名
    字节 = wp_crc_gate.段规范字节("臂甲", "WP-段-001", "abc123", 1)
    assert "缝" not in 字节.decode("utf-8")
    assert "seam" not in 字节.decode("utf-8").lower()
    # 同一身份+载荷，规范字节与指纹稳定可复算
    assert wp_crc_gate.算摘要指纹("臂甲", "WP-段-001", "abc123", 1) == hashlib.sha256(字节).hexdigest()


def test_真双线程同段号提交对撞失败闭(monkeypatch, tmp_path):
    import app.db as db

    库文件 = tmp_path / "对撞.db"
    monkeypatch.setattr(db, "数据目录", tmp_path)
    monkeypatch.setattr(db, "库路径", 库文件)
    c0 = db.连接()
    教索栈.初始化(c0)
    教索栈.清场归零(c0)
    c0.close()

    结果: list[dict] = []
    锁 = threading.Lock()
    屏障 = threading.Barrier(2)

    def 工(名: str) -> None:
        c = db.连接()  # 每线程独立连接
        try:
            屏障.wait(timeout=10)
            r = wp_crc_gate.提交航点段(
                c,
                段号="WP-对撞-同号",
                臂号="臂甲",
                位姿数据=f"collision-{名}",
                序=1,
                点号=f"点-对撞-{名}",
            )
            with 锁:
                结果.append(r)
        finally:
            c.close()

    t1 = threading.Thread(target=工, args=("T1",), name="对撞T1")
    t2 = threading.Thread(target=工, args=("T2",), name="对撞T2")
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)
    assert not t1.is_alive() and not t2.is_alive()

    assert len(结果) == 2
    成功 = [r for r in 结果 if r.get("ok")]
    失败 = [r for r in 结果 if not r.get("ok")]
    assert len(成功) == 1
    assert len(失败) == 1
    assert 失败[0]["错码"] == wp_crc_gate.错码_对撞 == "段提交对撞"

    c = db.连接()
    assert c.execute("SELECT COUNT(*) FROM 录点链 WHERE 段号='WP-对撞-同号'").fetchone()[0] == 1
    assert c.execute(
        "SELECT COUNT(*) FROM 录点链 WHERE 段号='WP-对撞-同号' AND CRC证号 IS NOT NULL"
    ).fetchone()[0] == 1
    assert wp_crc_gate.闸验回放(c, "臂甲")["ok"] is True
    c.close()


def test_http提交键与开回放键拆开_抽封后红(monkeypatch, tmp_path):
    import app.routers.核心 as 核心
    from fastapi.testclient import TestClient

    库文件 = tmp_path / "http.db"

    def 厂() -> sqlite3.Connection:
        cc = sqlite3.connect(库文件)
        cc.row_factory = sqlite3.Row
        return cc

    monkeypatch.setattr(核心, "连接", 厂)
    c = 厂()
    教索栈.初始化(c)
    教索栈.清场归零(c)
    c.close()

    from app.main import app

    client = TestClient(app)  # 不进 with：不触发 startup 落默认库
    r = client.post("/api/航CRC/提交段", json={"段号": "HTTP-段-1", "臂号": "臂甲", "位姿数据": "hello"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True and body["CRC证号"].startswith("航CRC")

    册 = client.get("/api/航CRC/段册").json()
    行 = [x for x in 册 if x["段号"] == "HTTP-段-1"]
    assert len(行) == 1 and 行[0]["封印有无"] is True

    # 提交键不碰回放：此时无放轨；显式走开回放键才绿
    assert client.get("/api/情概况").json()["回放中"] == 0
    放 = client.post("/api/开回放").json()
    assert 放["ok"] is True, 放
    assert client.get("/api/情概况").json()["回放中"] == 1

    # 中文段号走 ASCII 模板参数 {seg} 的读 CRC / 核封印路由（Starlette 占位名须 ASCII）
    读 = client.get("/api/航CRC/读CRC/HTTP-段-1")
    assert 读.status_code == 200, 读.text
    assert 读.json()["CRC证号"] == body["CRC证号"]
    核票 = client.get("/api/航CRC/核封印/HTTP-段-1").json()
    assert 核票["有效"] is True and 核票["错码"] == ""
    缺失 = client.get("/api/航CRC/读CRC/不存在段")
    assert 缺失.status_code == 404 and "航点段缺失" in 缺失.json()["detail"]

    # 抽封印后走开回放键 → 红
    抽 = client.post("/api/航CRC/抽封印", json={"段号": "HTTP-段-1"})
    assert 抽.status_code == 200 and 抽.json()["ok"] is True
    再放 = client.post("/api/开回放").json()
    assert 再放["ok"] is False and 再放["错码"] == "航点CRC空"

    # 教索核 HTTP 列齐全
    核 = client.get("/api/教索核").json()
    assert "航CRC段册" in 核 and 核["航CRC封印齐"] is False


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
