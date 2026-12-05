"""航点段 CRC 封印闸（模块名固定：wp_crc_gate）。

单一权威线（全程只跟一条线，并行双权威即错）：
    CRC 封印只钉在「录点链」段侧列上——
    录点链.CRC证号（航CRC 前缀证号）、录点链.摘要指纹（段规范字节的 sha256）、
    录点链.封印态（封/残/无）。
    不另建独立封印表，不与回放轨、关节态并联权威；
    录点链主写，回放轨旁听，关节态旁听。

口径钉死：
- 提交航点段与写 CRC 封印在同一事务、同一行内完成（同窗）；任一步失败整体不可见，
  即「提交与封印同窗失败闭」。
- 段规范字节带版本标签与字段标签，是摘要指纹与样张字节对拍的唯一来源。
- 接缝/缝差类列（任何 seam/缝差/接缝连续字段）禁止进入 CRC 断言与规范字节。
- 开回放前必须过闸：无封印（航点CRC空）、半写残（航CRC半写残）、摘要漂移
  （航CRC摘要不符）、邻段票串（邻段封印票串）一律失败闭，绝不写「放成」账。

错码字符串是对外口径，测试与脚本按字面断言，勿改。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

# ---- 口径常量 -------------------------------------------------------------

CRC前缀 = "航CRC"
版本标签 = "WP-CRC-SEGMENT/1"

态_封 = "封"   # 封印完整有效
态_残 = "残"   # 半写/砍半/撕裂残留
态_无 = "无"   # 无封印列

错码_无封印 = "航点CRC空"      # CRC 栏空：题面「错码航点CRC空」
错码_半写 = "航CRC半写残"      # 封印砍半/半写残留
错码_不符 = "航CRC摘要不符"    # 段摘要漂移/证号指纹对不上
错码_对撞 = "段提交对撞"       # 同段号真并发提交撞唯一约束
错码_串票 = "邻段封印票串"     # 拿邻段证号来核本段
错码_缺段 = "航点段缺失"
错码_无段 = "无活航点段"

指纹长度 = 64  # sha256 hex 全长；砍半即 32


# ---- 规范字节与指纹（字节对拍的唯一真源） --------------------------------


def 段规范字节(臂号: str, 段号: str, 位姿摘要: str, 序: int | str | None = None) -> bytes:
    """构造航点段的规范字节。

    只收录身份与段载荷摘要字段；严禁加入接缝缝差列。
    字段顺序固定、标签固定、UTF-8、LF 换行，保证样张可按段号过滤后逐字节对拍。
    """
    行 = [
        版本标签,
        f"臂号={臂号}",
        f"段号={段号}",
    ]
    if 序 is not None:
        行.append(f"序={序}")
    行.append(f"位姿摘要={位姿摘要}")
    return ("\n".join(行) + "\n").encode("utf-8")


def 算摘要指纹(臂号: str, 段号: str, 位姿摘要: str, 序: int | str | None = None) -> str:
    return hashlib.sha256(段规范字节(臂号, 段号, 位姿摘要, 序)).hexdigest()


def 造CRC证号(臂号: str, 段号: str, 摘要指纹: str) -> str:
    """CRC 证号：固定「航CRC」前缀，绑定臂号/段号/指纹片段。"""
    return f"{CRC前缀}-{臂号}-{段号}-{摘要指纹[:12]}"


def 载荷摘要(位姿数据: str) -> str:
    """段原始位姿数据 → 16 位载荷摘要（与教索栈._摘要同口径）。"""
    return hashlib.sha256(str(位姿数据).encode("utf-8")).hexdigest()[:16]


# ---- 库结构 ---------------------------------------------------------------

_CRC列 = [
    ("段号", "TEXT"),
    ("CRC证号", "TEXT"),
    ("摘要指纹", "TEXT"),
    ("封印态", "TEXT NOT NULL DEFAULT '无'"),
    ("封时", "REAL"),
]


def 初始化(c: sqlite3.Connection) -> None:
    """确保录点链段侧 CRC 列与段号唯一索引存在（幂等，含旧库迁移）。"""
    列 = {r[1] for r in c.execute("PRAGMA table_info(录点链)").fetchall()}
    for 名, 定义 in _CRC列:
        if 名 not in 列:
            c.execute(f"ALTER TABLE 录点链 ADD COLUMN {名} {定义}")
    # 同段号并发提交的硬约束：真双线程对撞时输家必撞此唯一索引。
    c.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS 索引_录点链_段号唯一 "
        "ON 录点链(段号) WHERE 段号 IS NOT NULL"
    )
    c.execute("CREATE INDEX IF NOT EXISTS 索引_录点链_CRC证号 ON 录点链(CRC证号)")
    c.commit()


# ---- 提交（提交键，与开回放键严格拆开） ------------------------------------


def 下一段序(c: sqlite3.Connection, 臂号: str) -> int:
    row = c.execute("SELECT COALESCE(MAX(序), 0) AS m FROM 录点链 WHERE 臂号=?", (臂号,)).fetchone()
    return int(row["m"] if isinstance(row, sqlite3.Row) else row[0]) + 1


def 提交航点段(
    c: sqlite3.Connection,
    *,
    段号: str,
    臂号: str = "臂甲",
    位姿摘要: str | None = None,
    位姿数据: str | None = None,
    序: int | None = None,
    点号: str | None = None,
    封时: float | None = None,
) -> dict[str, Any]:
    """提交一个航点段并在同一行/同一事务内钉好 CRC 封印。

    成功返回 ok=True 与证号/指纹；同段号对撞或写入失败返回 ok=False、
    错码=段提交对撞（失败闭），不抛异常、不留半行。
    """
    段号 = str(段号).strip()
    臂号 = str(臂号).strip()
    if not 段号:
        raise ValueError("段号不能为空")
    if not 臂号:
        raise ValueError("臂号不能为空")
    if 位姿摘要 is None or str(位姿摘要).strip() == "":
        if 位姿数据 is not None:
            位姿摘要 = 载荷摘要(位姿数据)
        else:
            位姿摘要 = 载荷摘要(f"pose-{臂号}-{段号}")
    位姿摘要 = str(位姿摘要)
    if 序 is None:
        序 = 下一段序(c, 臂号)
    序 = int(序)
    指纹 = 算摘要指纹(臂号, 段号, 位姿摘要, 序)
    证号 = 造CRC证号(臂号, 段号, 指纹)
    点号 = 点号 or f"点-{段号}"
    ts = float(封时) if 封时 is not None else time.time()
    try:
        c.execute(
            "INSERT INTO 录点链"
            "(点号,段号,臂号,位姿摘要,序,态,CRC证号,摘要指纹,封印态,封时) "
            "VALUES(?,?,?,?,?,'活',?,?,?,?)",
            (点号, 段号, 臂号, 位姿摘要, 序, 证号, 指纹, 态_封, ts),
        )
        c.commit()
    except (sqlite3.IntegrityError, sqlite3.OperationalError) as e:
        # 段号唯一索引对撞（真并发/重复提交）或写锁竞争：回滚，失败闭。
        # 对撞场景下输家绝不允许拿到 ok，也绝不允许留下半行/双封印。
        c.rollback()
        return {"ok": False, "错码": 错码_对撞, "段号": 段号, "详情": f"{type(e).__name__}:{e}"}
    return {
        "ok": True,
        "夹具": "wp_crc",
        "段号": 段号,
        "臂号": 臂号,
        "序": 序,
        "CRC证号": 证号,
        "摘要指纹": 指纹,
        "封印态": 态_封,
    }


# ---- 读 CRC 列与核证 ------------------------------------------------------


def 读CRC列(c: sqlite3.Connection, 段号: str) -> dict[str, Any] | None:
    """直读录点链段侧 CRC 列（原始值，半写时可能是半截串）。段不存在返回 None。"""
    row = c.execute(
        "SELECT 点号,段号,臂号,位姿摘要,序,态,CRC证号,摘要指纹,封印态,封时 "
        "FROM 录点链 WHERE 段号=? OR 点号=? LIMIT 1",
        (段号, 段号),
    ).fetchone()
    return dict(row) if row is not None else None


def 核封印(c: sqlite3.Connection, 段号: str, 证号: str | None = None) -> dict[str, Any]:
    """按题面口径核一个航点段的 CRC 封印（臂号、段号、摘要、证号四要素）。

    「封印有无」口径钉死：只有证号前缀/长度/指纹重算全部一致才算有封印；
    空列→航点CRC空，砍半/残态→航CRC半写残，指纹漂移/证号不符→航CRC摘要不符，
    外部传入的他段证号→邻段封印票串。
    """
    row = 读CRC列(c, 段号)
    if row is None:
        return {
            "段号": str(段号),
            "臂号": "",
            "找到": False,
            "封印有无": False,
            "有效": False,
            "CRC证号": "",
            "摘要指纹": "",
            "封印态": 态_无,
            "错码": 错码_缺段,
        }
    键段号 = row["段号"] or row["点号"]
    臂号 = row["臂号"]
    序 = row["序"]
    位姿摘要 = row["位姿摘要"]
    指纹应 = 算摘要指纹(臂号, 键段号, 位姿摘要, 序)
    证号应 = 造CRC证号(臂号, 键段号, 指纹应)
    原证 = (row["CRC证号"] or "").strip()
    原指纹 = (row["摘要指纹"] or "").strip()
    原态 = row["封印态"] or 态_无

    # 邻段票禁串：显式拿一张证号来核，必须就是本段自己的票。
    if 证号 is not None and str(证号).strip() != 原证:
        return {
            "段号": 键段号,
            "臂号": 臂号,
            "找到": True,
            "封印有无": False,
            "有效": False,
            "CRC证号": 原证,
            "摘要指纹": 原指纹,
            "封印态": 原态,
            "错码": 错码_串票,
            "给票": str(证号),
        }

    有列 = bool(原证) and bool(原指纹)
    if not 有列:
        # CRC 栏空：无封印（含被抽封印后 NULL 的路径）
        码 = 错码_无封印
    else:
        残缺 = 原态 == 态_残 or len(原指纹) < 指纹长度 or len(原证) < len(证号应)
        # hmac.compare_digest 不接受非 ASCII str，统一按 UTF-8 字节比
        指纹合 = hmac.compare_digest(原指纹.encode("utf-8"), 指纹应.encode("utf-8"))
        证号合 = hmac.compare_digest(原证.encode("utf-8"), 证号应.encode("utf-8"))
        if not 指纹合 or not 证号合:
            # 砍半/半写残留有明显残缺特征；完整但对不上则是段摘要漂移。
            码 = 错码_半写 if 残缺 else 错码_不符
        else:
            码 = ""

    有效 = 码 == ""
    return {
        "段号": 键段号,
        "臂号": 臂号,
        "找到": True,
        "CRC证号": 原证,
        "摘要指纹": 原指纹,
        "期望指纹": 指纹应,
        "封印态": 原态,
        "封印有无": 有效,
        "有效": 有效,
        "错码": 码,
    }


def 读有效CRC(c: sqlite3.Connection, 段号: str) -> dict[str, Any] | None:
    """读 CRC 列的归一有效视图：半写/无封印/漂移一律回空（None）。"""
    k = 核封印(c, 段号)
    return k if k["有效"] else None


def 闸验回放(c: sqlite3.Connection, 臂号: str = "臂甲") -> dict[str, Any]:
    """开回放前的 CRC 总闸：该臂所有活段必须段段封印有效，任一失败闭。"""
    rows = c.execute(
        "SELECT 点号,段号 FROM 录点链 WHERE 臂号=? AND 态='活' ORDER BY 序, 点号",
        (臂号,),
    ).fetchall()
    if not rows:
        return {"ok": False, "错码": 错码_无段, "段册": []}
    册: list[dict[str, Any]] = []
    for r in rows:
        键 = r["段号"] or r["点号"]
        k = 核封印(c, 键)
        册.append(k)
        if not k["有效"]:
            return {"ok": False, "错码": k["错码"], "段号": 键, "段册": 册}
    return {"ok": True, "封印段": len(册), "段册": 册, "CRC号": 册[0]["CRC证号"]}


# ---- 抽封印 / 半写注入 / 回滚 / 补封（点验与脚本用） -----------------------


def 抽封印(c: sqlite3.Connection, 段号: str) -> dict[str, Any]:
    """抽掉 CRC 封印列但保留航点段行本身（抽封印复测路径）。"""
    if 读CRC列(c, 段号) is None:
        return {"ok": False, "错码": 错码_缺段, "段号": 段号}
    c.execute(
        "UPDATE 录点链 SET CRC证号=NULL, 摘要指纹=NULL, 封印态=?, 封时=NULL "
        "WHERE 段号=? OR 点号=?",
        (态_无, 段号, 段号),
    )
    c.commit()
    return {"ok": True, "段号": 段号, "抽封印": True}


def 模拟半写(c: sqlite3.Connection, 段号: str, 切分: int = 2) -> dict[str, Any]:
    """故障注入：把已封印章的证号/指纹砍半并置残态（模拟 CRC 封印半写落盘）。

    这是 wp_crc_torn 夹具与 scripts/CRC封印半写.py 使用的半写路径；
    落盘后重新拉起连接，闸必须判残、禁假齐。
    """
    row = 读CRC列(c, 段号)
    if row is None:
        raise ValueError(f"半写目标航点段不存在:{段号}")
    指纹 = row["摘要指纹"] or ""
    证号 = row["CRC证号"] or ""
    半指纹 = 指纹[: max(1, len(指纹) // 切分)] if 指纹 else ""
    半证号 = 证号[: max(1, len(证号) // 切分)] if 证号 else ""
    c.execute(
        "UPDATE 录点链 SET 摘要指纹=?, CRC证号=?, 封印态=? WHERE 段号=? OR 点号=?",
        (半指纹, 半证号, 态_残, 段号, 段号),
    )
    c.commit()
    return {
        "ok": True,
        "段号": 段号,
        "半指纹": 半指纹,
        "半证号": 半证号,
        "指纹长": len(半指纹),
        "证号长": len(半证号),
    }


def 半写后回滚(c: sqlite3.Connection, 段号: str) -> dict[str, Any]:
    """在事务内制造半写然后 rollback：证明同窗事务回滚后原封印完好（半写回滚）。"""
    row = 读CRC列(c, 段号)
    if row is None:
        raise ValueError(f"回滚目标航点段不存在:{段号}")
    原指纹 = row["摘要指纹"] or ""
    原证 = row["CRC证号"] or ""
    c.execute(
        "UPDATE 录点链 SET 摘要指纹=?, CRC证号=?, 封印态=? WHERE 段号=? OR 点号=?",
        (原指纹[: max(1, len(原指纹) // 2)], 原证[: max(1, len(原证) // 2)], 态_残, 段号, 段号),
    )
    c.rollback()
    k = 核封印(c, 段号)
    return {
        "段号": 段号,
        "回滚后有效": bool(k["有效"]),
        "错码": k["错码"],
        "指纹完整": k["摘要指纹"] == 原指纹,
        "证号完整": k["CRC证号"] == 原证,
    }


def 补封印(c: sqlite3.Connection, 段号: str) -> dict[str, Any]:
    """按段内载荷重算并补回完整封印（半写/抽封后的修复路径）。"""
    row = 读CRC列(c, 段号)
    if row is None:
        return {"ok": False, "错码": 错码_缺段, "段号": 段号}
    键段号 = row["段号"] or row["点号"]
    指纹 = 算摘要指纹(row["臂号"], 键段号, row["位姿摘要"], row["序"])
    证号 = 造CRC证号(row["臂号"], 键段号, 指纹)
    c.execute(
        "UPDATE 录点链 SET CRC证号=?, 摘要指纹=?, 封印态=?, 封时=? WHERE 段号=? OR 点号=?",
        (证号, 指纹, 态_封, time.time(), 段号, 段号),
    )
    c.commit()
    return 核封印(c, 段号)


# ---- 教索核列册 / 指纹导出 / 样张字节对拍 --------------------------------


def 段册核证(c: sqlite3.Connection, 臂号: str | None = None) -> list[dict[str, Any]]:
    """教索核 / 录点链 CRC 模块的列册：CRC号、臂号、封印有无、段号、摘要指纹。"""
    sql = "SELECT 臂号,段号,点号 FROM 录点链"
    args: tuple[Any, ...] = ()
    if 臂号:
        sql += " WHERE 臂号=?"
        args = (臂号,)
    # 主臂臂甲置顶，其余臂按名字；臂内按序、段号（避免 UTF-8 字节序把臂乙排到臂甲前）
    sql += " ORDER BY CASE 臂号 WHEN '臂甲' THEN 0 ELSE 1 END, 序, 段号, 点号"
    册: list[dict[str, Any]] = []
    for r in c.execute(sql, args).fetchall():
        键 = r["段号"] or r["点号"]
        k = 核封印(c, 键)
        册.append(
            {
                "CRC号": k["CRC证号"],
                "臂号": k["臂号"],
                "封印有无": k["有效"],
                "段号": k["段号"],
                "摘要指纹": k["摘要指纹"],
                "封印态": k["封印态"],
                "核验": "有效" if k["有效"] else k["错码"],
            }
        )
    return 册


def 导出指纹册(c: sqlite3.Connection) -> list[dict[str, Any]]:
    """导出摘要指纹册（含复算指纹，供离线核证）。"""
    return [
        {
            "段号": x["段号"],
            "臂号": x["臂号"],
            "CRC号": x["CRC号"],
            "摘要指纹": x["摘要指纹"],
            "封印有无": x["封印有无"],
            "核验": x["核验"],
        }
        for x in 段册核证(c)
    ]


def 写指纹册文件(c: sqlite3.Connection, 路径: str | Path) -> int:
    路径 = Path(路径)
    路径.parent.mkdir(parents=True, exist_ok=True)
    册 = 导出指纹册(c)
    路径.write_text(json.dumps(册, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(册)


def 导出样张(
    c: sqlite3.Connection,
    路径: str | Path,
    段号过滤: str | set[str] | list[str] | None = None,
) -> int:
    """导出航点段样张 JSONL：每行一个段，含「段字节」原文与指纹。

    验收方式：按段号过滤出目标行，把 段字节 重新 encode 后与
    段规范字节(...) 逐字节对拍，并核对 sha256 == 摘要指纹。
    """
    if isinstance(段号过滤, str):
        过滤集 = {段号过滤}
    elif 段号过滤 is not None:
        过滤集 = set(段号过滤)
    else:
        过滤集 = None
    路径 = Path(路径)
    路径.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with 路径.open("w", encoding="utf-8", newline="\n") as f:
        rows = c.execute(
            "SELECT 臂号,段号,点号,序,位姿摘要,CRC证号,摘要指纹 FROM 录点链 ORDER BY 序, 段号"
        ).fetchall()
        for r in rows:
            段号 = r["段号"] or r["点号"]
            if 过滤集 is not None and 段号 not in 过滤集:
                continue
            字节 = 段规范字节(r["臂号"], 段号, r["位姿摘要"], r["序"])
            rec = {
                "格式": "WP-CRC-样张/1",
                "段号": 段号,
                "臂号": r["臂号"],
                "序": r["序"],
                "位姿摘要": r["位姿摘要"],
                "CRC号": r["CRC证号"] or "",
                "摘要指纹": r["摘要指纹"] or "",
                "段字节": 字节.decode("utf-8"),
                "字节长度": len(字节),
                "指纹复算": hashlib.sha256(字节).hexdigest(),
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1
    return n


# ---- 题面夹具：wp_crc_ok / wp_crc_torn ------------------------------------

WP_CRC_OK_段 = [
    {"臂号": "臂甲", "段号": "WP-段-001", "载荷": "wp-crc-pose-001", "序": 1},
    {"臂号": "臂甲", "段号": "WP-段-002", "载荷": "wp-crc-pose-002", "序": 2},
    {"臂号": "臂乙", "段号": "WP-段-003", "载荷": "wp-crc-pose-003", "序": 1},
]

_固定封时 = 1733400000.0  # 固定时间，保证样张/报告可复现


def 夹具_wp_crc_ok(c: sqlite3.Connection) -> dict[str, Any]:
    """wp_crc_ok：三段确定性好封印（含臂甲邻段两段 + 臂乙一段）。

    全部走真实「提交航点段」键提交并同窗封印，不是旁路造假行。
    """
    段出: list[dict[str, Any]] = []
    for s in WP_CRC_OK_段:
        r = 提交航点段(
            c,
            臂号=s["臂号"],
            段号=s["段号"],
            位姿摘要=载荷摘要(s["载荷"]),
            序=s["序"],
            点号=f"点-{s['段号']}",
            封时=_固定封时,
        )
        if not r.get("ok"):
            raise RuntimeError(f"wp_crc_ok 夹具提交失败: {r}")
        段出.append(r)
    return {"夹具": "wp_crc_ok", "c": c, "段": 段出}


def 夹具_wp_crc_torn(c: sqlite3.Connection) -> dict[str, Any]:
    """wp_crc_torn：在 wp_crc_ok 基础上把邻段 WP-段-002 半写砍残。"""
    好 = 夹具_wp_crc_ok(c)
    半 = 模拟半写(c, "WP-段-002")
    好["夹具"] = "wp_crc_torn"
    好["半写"] = 半
    return 好
