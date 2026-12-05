"""航CRC 验收测试公共夹具。

- 把 backend/ 挂到 sys.path，保证从任意 cwd 调 pytest 都能 import app。
- 每个用例一个临时 sqlite 库（不碰 backend/data/教索.db）。
- 题面夹具名固定：wp_crc_ok（三段好封印）、wp_crc_torn（WP-段-002 砍半残）。
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

后端目录 = Path(__file__).resolve().parents[1]
if str(后端目录) not in sys.path:
    sys.path.insert(0, str(后端目录))

from app.modules import 教索栈, wp_crc_gate  # noqa: E402


@pytest.fixture
def 库(tmp_path: Path):
    c = sqlite3.connect(tmp_path / "wp_crc_验收.db")
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    教索栈.初始化(c)
    教索栈.清场归零(c)
    yield c
    c.close()


@pytest.fixture
def wp_crc_ok(库):
    """夹具 wp_crc_ok：确定性三段、全程走真实提交键并同窗封印。"""
    return wp_crc_gate.夹具_wp_crc_ok(库)


@pytest.fixture
def wp_crc_torn(库):
    """夹具 wp_crc_torn：好封印基础上把 WP-段-002 半写砍残。"""
    return wp_crc_gate.夹具_wp_crc_torn(库)
