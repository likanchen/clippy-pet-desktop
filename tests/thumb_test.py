# -*- coding: utf-8 -*-
"""换肤菜单缩略图验证。"""
import os
import tempfile

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clippy_pet as cp

cp.SETTINGS_FILE = os.path.join(tempfile.mkdtemp(), "t.json")
pet = cp.ClippyPet()
pet._build_menu()
thumbs = pet._skin_thumbs
assert len(thumbs) == len(cp.SKINS), len(thumbs)
for sid, t in thumbs.items():
    ew = max(44, int(round(58 * cp.UI_SCALE)))
    eh = max(33, int(round(44 * cp.UI_SCALE)))
    assert t.width() == ew and t.height() == eh, (sid, t.width(), t.height())
    print(sid, "thumb", t.width(), "x", t.height())
print("THUMB OK: %d 张缩略图" % len(thumbs))
