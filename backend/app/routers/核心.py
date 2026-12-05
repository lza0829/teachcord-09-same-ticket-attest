from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接
from app.modules import 教索栈, wp_crc_gate

api = APIRouter()


class 窗体(BaseModel):
    条数: int = Field(default=3, ge=1, le=8)


class 提交段窗体(BaseModel):
    段号: str = Field(..., min_length=1, max_length=64)
    臂号: str = Field(default="臂甲", min_length=1, max_length=32)
    位姿摘要: str | None = None
    位姿数据: str | None = None
    序: int | None = Field(default=None, ge=1)


class 段号窗体(BaseModel):
    段号: str = Field(..., min_length=1, max_length=64)


def _run(fn, *a, **kw):
    c = 连接()
    try:
        return fn(c, *a, **kw)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


@api.get("/api/健康")
def 健康():
    return {"ok": True, "名": "教索"}


@api.get("/api/情概况")
def 情概况():
    return _run(教索栈.情概况)


@api.get("/api/列表/{name}")
def 列表(name: str):
    return _run(教索栈.列表, name)


@api.post("/api/清场归零")
def 清场归零():
    return _run(教索栈.清场归零)


@api.post("/api/灌一撮录点")
def 灌一撮录点(body: 窗体):
    return _run(教索栈.灌一撮录点, body.条数)


@api.post("/api/开回放")
def 开回放():
    return _run(教索栈.开回放)


@api.post("/api/扳急停")
def 扳急停():
    return _run(教索栈.扳急停)


@api.post("/api/松急停")
def 松急停():
    return _run(教索栈.松急停)


@api.post("/api/半截录点")
def 半截录点():
    return _run(教索栈.半截录点)


@api.get("/api/教索核")
def 教索核():
    return _run(教索栈.教索核)


# ---- 航点段 CRC 封印（wp_crc_gate）：提交键与开回放键拆开 ----


@api.post("/api/航CRC/提交段")
def 航CRC提交段(body: 提交段窗体):
    """提交航点段并同窗钉 CRC 封印（独立提交键，不触发回放）。"""
    return _run(
        wp_crc_gate.提交航点段,
        段号=body.段号,
        臂号=body.臂号,
        位姿摘要=body.位姿摘要,
        位姿数据=body.位姿数据,
        序=body.序,
    )


@api.get("/api/航CRC/段册")
def 航CRC段册():
    """教索核/录点链 CRC 模块列册：CRC号、臂号、封印有无、段号、摘要指纹。"""
    return _run(wp_crc_gate.段册核证)


@api.get("/api/航CRC/读CRC/{seg}")
def 航CRC读CRC(seg: str):
    # 路径模板参数名必须 ASCII（Starlette 路径编译器不认中文占位名）；段号值可含中文
    row = _run(wp_crc_gate.读CRC列, seg)
    if row is None:
        raise HTTPException(404, f"航点段缺失:{seg}")
    return row


@api.get("/api/航CRC/核封印/{seg}")
def 航CRC核封印(seg: str, 证号: str | None = None):
    return _run(wp_crc_gate.核封印, seg, 证号)


@api.get("/api/航CRC/闸验")
def 航CRC闸验(臂号: str = "臂甲"):
    return _run(wp_crc_gate.闸验回放, 臂号)


@api.post("/api/航CRC/抽封印")
def 航CRC抽封印(body: 段号窗体):
    return _run(wp_crc_gate.抽封印, body.段号)


@api.post("/api/航CRC/半写")
def 航CRC半写(body: 段号窗体):
    return _run(wp_crc_gate.模拟半写, body.段号)


@api.post("/api/航CRC/补封印")
def 航CRC补封印(body: 段号窗体):
    return _run(wp_crc_gate.补封印, body.段号)


@api.get("/api/航CRC/导出指纹")
def 航CRC导出指纹():
    return _run(wp_crc_gate.导出指纹册)
