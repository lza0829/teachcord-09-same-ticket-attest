"""教索主链：示教录点 → 回放 → 急停互锁 → 围栏核证。"""
from __future__ import annotations

import hashlib
import time
from typing import Any

from app.modules import wp_crc_gate


DDL = """
CREATE TABLE IF NOT EXISTS 录点链 (
  点号 TEXT PRIMARY KEY,
  段号 TEXT,
  臂号 TEXT NOT NULL,
  位姿摘要 TEXT NOT NULL,
  序 INTEGER NOT NULL,
  态 TEXT NOT NULL,
  CRC证号 TEXT,
  摘要指纹 TEXT,
  封印态 TEXT NOT NULL DEFAULT '无',
  封时 REAL
);
CREATE TABLE IF NOT EXISTS 回放轨 (
  轨号 TEXT PRIMARY KEY,
  链号 TEXT NOT NULL,
  进度序 INTEGER NOT NULL,
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 急停栓 (
  栓号 TEXT PRIMARY KEY,
  态 TEXT NOT NULL,
  时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 围栏区 (
  区号 TEXT PRIMARY KEY,
  名 TEXT NOT NULL,
  边界摘要 TEXT NOT NULL,
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 关节态 (
  臂号 TEXT PRIMARY KEY,
  当前摘要 TEXT NOT NULL,
  更新时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 传感册 (
  传感号 TEXT PRIMARY KEY,
  臂号 TEXT NOT NULL,
  读数摘要 TEXT NOT NULL,
  时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 回放账 (
  账号 TEXT PRIMARY KEY,
  轨号 TEXT NOT NULL,
  结果 TEXT NOT NULL,
  时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  说明 TEXT NOT NULL,
  态 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 半截脏 (
  键 TEXT PRIMARY KEY,
  脏 INTEGER NOT NULL
);
"""


def 初始化(c) -> None:
    c.executescript(DDL)
    c.commit()
    # 航点段 CRC 封印：段侧列 + 段号唯一索引（单一权威线，见 wp_crc_gate）
    wp_crc_gate.初始化(c)


def _now() -> float:
    return time.time()


def _摘要(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def 清场归零(c) -> dict:
    for t in ("录点链", "回放轨", "围栏区", "关节态", "传感册", "回放账", "半截脏"):
        c.execute(f"DELETE FROM {t}")
    c.execute("DELETE FROM 急停栓")
    c.execute("INSERT INTO 急停栓(栓号,态,时) VALUES(?,?,?)", ("栓甲", "松", _now()))
    c.execute(
        "INSERT INTO 围栏区(区号,名,边界摘要,态) VALUES(?,?,?,?)",
        ("区甲", "作业围栏", _摘要("fence-A"), "开"),
    )
    c.execute(
        "INSERT INTO 关节态(臂号,当前摘要,更新时) VALUES(?,?,?)",
        ("臂甲", _摘要("home"), _now()),
    )
    c.execute(
        "INSERT INTO 传感册(传感号,臂号,读数摘要,时) VALUES(?,?,?,?)",
        ("感甲", "臂甲", _摘要("0"), _now()),
    )
    c.execute("DELETE FROM 半截脏")
    c.execute("INSERT INTO 半截脏(键,脏) VALUES('录点',0)")
    c.commit()
    return {"ok": True, "急停": "松", "围栏": 1}


def 灌一撮录点(c, 条数: int = 3) -> dict:
    n = max(1, min(条数, 6))
    ts = _now()
    出 = []
    for i in range(n):
        点号 = f"点-{int(ts)}-{i}"
        摘要 = _摘要(f"pose-{i}-{ts}")
        # 录点链主写：提交航点段与 CRC 封印同一行同窗完成（提交键内建封印）
        封 = wp_crc_gate.提交航点段(
            c,
            段号=f"段-{int(ts)}-{i + 1:03d}",
            臂号="臂甲",
            位姿摘要=摘要,
            序=i + 1,
            点号=点号,
            封时=ts,
        )
        if not 封.get("ok"):
            raise RuntimeError(f"录点段 CRC 封印失败闭：{封}")
        c.execute(
            "UPDATE 关节态 SET 当前摘要=?,更新时=? WHERE 臂号=?",
            (摘要, ts, "臂甲"),
        )
        出.append({"点号": 点号, "序": i + 1, "CRC证号": 封["CRC证号"]})
    c.commit()
    return {"ok": True, "行": 出}


def 开回放(c) -> dict:
    栓 = c.execute("SELECT 态 FROM 急停栓 WHERE 栓号='栓甲'").fetchone()
    if 栓 and 栓["态"] == "扳":
        return {"ok": False, "错码": "急停已扳"}
    点 = c.execute(
        "SELECT COUNT(*) FROM 录点链 WHERE 臂号='臂甲' AND 态='活'"
    ).fetchone()[0]
    if 点 == 0:
        return {"ok": False, "错码": "无活录点"}
    # CRC 封印闸：无封印/半写残/摘要漂/邻段串票一律失败闭，不得放成
    闸 = wp_crc_gate.闸验回放(c, "臂甲")
    if not 闸.get("ok"):
        return {"ok": False, "错码": 闸["错码"], "段号": 闸.get("段号")}
    栏 = c.execute("SELECT 态 FROM 围栏区 WHERE 区号='区甲'").fetchone()
    if 栏 and 栏["态"] != "开":
        return {"ok": False, "错码": "围栏已封"}
    ts = _now()
    轨号 = f"轨-{int(ts)}"
    c.execute("UPDATE 回放轨 SET 态='停' WHERE 态='放'")
    c.execute(
        "INSERT INTO 回放轨(轨号,链号,进度序,态) VALUES(?,?,?,?)",
        (轨号, "链甲", 点, "放"),
    )
    c.execute(
        "INSERT INTO 回放账(账号,轨号,结果,时) VALUES(?,?,?,?)",
        (f"账-{轨号}", 轨号, "放成", ts),
    )
    c.commit()
    return {"ok": True, "轨号": 轨号, "进度序": 点}


def 扳急停(c) -> dict:
    ts = _now()
    c.execute("UPDATE 急停栓 SET 态=?,时=? WHERE 栓号='栓甲'", ("扳", ts))
    放 = c.execute("SELECT 轨号 FROM 回放轨 WHERE 态='放'").fetchall()
    for row in 放:
        c.execute("UPDATE 回放轨 SET 态='停' WHERE 轨号=?", (row["轨号"],))
        c.execute(
            "INSERT INTO 回放账(账号,轨号,结果,时) VALUES(?,?,?,?)",
            (f"账-急-{row['轨号']}-{int(ts)}", row["轨号"], "急停打断", ts),
        )
    c.commit()
    return {"ok": True, "急停": "扳", "打断轨": len(放)}


def 松急停(c) -> dict:
    c.execute("UPDATE 急停栓 SET 态=?,时=? WHERE 栓号='栓甲'", ("松", _now()))
    c.commit()
    return {"ok": True, "急停": "松"}


def 半截录点(c) -> dict:
    c.execute("UPDATE 半截脏 SET 脏=1 WHERE 键='录点'")
    c.commit()
    return {"ok": True, "半截脏": True}


def 教索核(c) -> dict:
    活点 = c.execute("SELECT COUNT(*) FROM 录点链 WHERE 态='活'").fetchone()[0]
    放中 = c.execute("SELECT COUNT(*) FROM 回放轨 WHERE 态='放'").fetchone()[0]
    栓 = c.execute("SELECT 态 FROM 急停栓 WHERE 栓号='栓甲'").fetchone()
    急停态 = 栓["态"] if 栓 else "松"
    栏 = c.execute("SELECT 态 FROM 围栏区 WHERE 区号='区甲'").fetchone()
    围栏态 = 栏["态"] if 栏 else "开"
    脏 = c.execute("SELECT 脏 FROM 半截脏 WHERE 键='录点'").fetchone()
    半截脏 = bool(脏 and 脏[0])
    急停松 = 急停态 == "松"
    围栏开 = 围栏态 == "开"
    # 急停扳起时允许无放中；半截脏则未齐
    核对位 = "通过" if (not 半截脏 and 围栏开 and (急停松 or 放中 == 0)) else "未齐"
    # 航点段 CRC 封印核证：教索核单列臂号/封印有无/段号/摘要指纹/CRC号
    航CRC段册 = wp_crc_gate.段册核证(c)
    CRC闸 = wp_crc_gate.闸验回放(c, "臂甲")
    return {
        "核对位": 核对位,
        "录点活": 活点,
        "回放中": 放中,
        "急停态": 急停态,
        "围栏态": 围栏态,
        "半截脏": 半截脏,
        "急停松": 急停松,
        "围栏开": 围栏开,
        "航CRC核对位": "通过" if CRC闸.get("ok") else "未齐",
        "航CRC封印齐": bool(CRC闸.get("ok")),
        "航CRC错码": CRC闸.get("错码", ""),
        "航CRC段册": 航CRC段册,
    }


def 列表(c, 名: str) -> list[dict[str, Any]]:
    允许 = {
        "录点链",
        "回放轨",
        "急停栓",
        "围栏区",
        "关节态",
        "传感册",
        "回放账",
        "空桩",
    }
    if 名 not in 允许:
        raise ValueError(f"未知表:{名}")
    rows = c.execute(f"SELECT * FROM {名}").fetchall()
    return [dict(r) for r in rows]


def 情概况(c) -> dict:
    return {
        "录点活": c.execute("SELECT COUNT(*) FROM 录点链 WHERE 态='活'").fetchone()[0],
        "回放中": c.execute("SELECT COUNT(*) FROM 回放轨 WHERE 态='放'").fetchone()[0],
        "急停态": (c.execute("SELECT 态 FROM 急停栓 WHERE 栓号='栓甲'").fetchone() or {"态": "松"})[
            "态"
        ],
        "围栏开": c.execute("SELECT COUNT(*) FROM 围栏区 WHERE 态='开'").fetchone()[0],
        "回放账": c.execute("SELECT COUNT(*) FROM 回放账").fetchone()[0],
        "空桩": c.execute("SELECT COUNT(*) FROM 空桩").fetchone()[0],
    }
