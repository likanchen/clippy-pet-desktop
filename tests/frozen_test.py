# -*- coding: utf-8 -*-
"""frozen 模式模拟（onefile）：APP_DIR=exe 目录、DATA_DIR=_MEIPASS、
设置持久化到用户目录（测试隔离到临时目录）。"""
import json
import os
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
sys.frozen = True
sys.executable = os.path.join(BASE, "dist", "ClippyPet-v0.2.22.exe")
# 模拟 onefile 解压目录（素材在其中）
sys._MEIPASS = BASE

import clippy_pet as cp  # noqa: E402

assert cp.APP_DIR == os.path.dirname(sys.executable), cp.APP_DIR
assert cp.DATA_DIR == BASE, cp.DATA_DIR
assert os.path.isdir(os.path.join(cp.DATA_DIR, "assets", "clippy", "frames"))
print("PATH OK: APP_DIR =", cp.APP_DIR)
print("DATA OK: DATA_DIR =", cp.DATA_DIR)

cp.SETTINGS_FILE = os.path.join(tempfile.mkdtemp(), "settings.json")
pet = cp.ClippyPet()
pet._save_settings()
sf = cp.SETTINGS_FILE
assert os.path.exists(sf)
data = json.load(open(sf, encoding="utf-8"))
assert "water_enabled" in data and "lang" in data
print("SAVE OK: 设置持久化到隔离目录 ->", sf)
os.remove(sf)
print("测试设置已清理")
pet._do_exit()
