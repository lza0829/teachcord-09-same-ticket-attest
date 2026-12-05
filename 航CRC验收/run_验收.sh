#!/usr/bin/env bash
# 航CRC 验收一键脚本：四测 + 回归单测 + 两脚本。
# 用法：bash 航CRC验收/run_验收.sh [python解释器]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${1:-${PYTHON:-python3}}"

echo "########## 0. Python: $($PY --version 2>&1) ##########"
"$PY" -c "import pytest" 2>/dev/null || {
  echo "缺少 pytest，先安装：$PY -m pip install -r $ROOT/backend/requirements.txt"
  exit 2
}

cd "$ROOT/backend"
echo "########## 1. 题面四测 ##########"
"$PY" -m pytest \
  tests/test_无封印假放红.py \
  tests/test_有封印可放绿.py \
  tests/test_封印砍半回空.py \
  tests/test_抽封印后再放红.py \
  -v

echo "########## 2. 补充单测 + 主链回归 ##########"
"$PY" -m pytest tests/test_航CRC门.py tests/test_主链.py -q

cd "$ROOT"
echo "########## 3. 脚本：段提交对撞（真双线程失败闭） ##########"
"$PY" scripts/段提交对撞.py

echo "########## 4. 脚本：CRC封印半写（全链 11 步） ##########"
"$PY" scripts/CRC封印半写.py

echo "########## 航CRC 验收全部通过：四测 + 回归 + 两脚本 ##########"
