# Changelog

Clippy 桌面宠物（likanchen/clippy-pet-desktop）发布记录。

## [v0.2.25] — 2026-12-28（托盘交互/菜单模型重构、可访问性与质量/发布门禁）

### 托盘与菜单
- **共享声明式菜单模型**：`clippy_menu` 改为先构建 `MenuNode` 菜单树，再由同一棵树渲染 Tk 右键菜单与 pystray 托盘菜单；每个节点带 `needs_visible` 标记与稳定 key，不再依赖遍历 Tk 菜单或 `menu.invoke` 索引。
- **托盘交互**：左键点击托盘图标默认切换显示/隐藏（菜单首项随状态显示「隐藏 Clippy」/「显示 Clippy」并带 default 高亮）；右键菜单顶部保留勾选式「点击穿透模式（快捷）」（与「窗口 → 点击穿透模式」区分），其后完整包含右键菜单（提醒 / 暂停提醒 / 定时日程 / 健康模式 / 待办清单 / 番茄钟 / 外观 / 窗口 / 设置 / 打招呼 / 提醒历史 / 重载台词包 / 关于 / 语言 / 退出）。
- **隐藏状态动作规则**：纯状态开关（置顶、点击穿透、免打扰、开机自启、快捷键动画、动作热键开关、提示音/音量/选择、自动更新/间隔、暂停提醒、安静时段、喝水/锻炼/护眼、健康模式开关、日程开关/删除、待办完成/重开/清理、番茄钟开始/停止、语言、退出等）在托盘隐藏时保持隐藏直接执行；需要界面/动画的动作（设置、打招呼、提醒历史、关于、重载台词包、各设置对话框、换肤/缩放/主题/表演动作、检查更新/镜像/动作热键配置与目标、添加日程/待办、查看待办等）会先显示宠物再执行；退出不显示宠物。
- **菜单刷新防抖**：托盘菜单按状态签名（菜单结构版本 + 勾选/穿透/隐藏/外观等状态）比较，签名未变时跳过重建；后台保存提醒历史等不相关操作不再重建托盘菜单，降低打断正在打开的菜单的风险。
- **拆分模块**：托盘图标/角标、菜单刷新、显隐/穿透与动作泵拆到 `clippy_tray.py`（`TrayMixin`）；设置中心与二级入口分发拆到 `clippy_ui_settings.py`（`SettingsHubMixin`）；主程序仅保留生命周期、动画与业务入口。

### 设置中心、键盘与可观测性
- **设置中心新增入口**：新增健康模式 / 护眼分区（一键开关 + 护眼开关），窗口分区新增「动作热键设置」；仍保留喝水/锻炼/稍后提醒/安静时段/番茄钟/快捷键/镜像/检查更新/重置位置/导出诊断。
- **键盘操作**：设置中心气泡菜单支持 `Tab` / `↑` `↓` 选择（高亮框）、`Enter` / `空格` 执行、`Esc` 关闭；消息气泡（SpeechBubble）支持同样键盘选择/执行与 `Esc` 关闭（不主动抢焦点）；输入框/快捷键/设置对话框原有 Enter/Esc 保留。屏幕阅读器与高对比度仍受 Tk 自绘气泡限制，后续继续改进。
- **性能可观测**：`pet_diag.log` 新增启动/重建耗时：`MENU-BUILD`、`FIRST-FRAME`、`TRAY started`、`MAINLOOP-START startup_ms`、`WINDOW-CREATED ms`、`TRAY-MENU ms/items`；用于评估 onefile 冷启动与托盘/菜单构建开销，未做无数据支撑的激进优化。

### CI、质量门禁与发布自动化
- **合并依赖更新**：合并 Dependabot PR #4（PyInstaller 6.22.3、mypy 2.5.0）。
- **可复用测试工作流**：新增 `test-suite.yml`（`workflow_call`），CI 与 Release 共用；测试矩阵 **Python 3.11 + 3.13**；CI 最小权限（`contents: read`）与 concurrency；构建仍固定 Python 3.11。
- **更严格静态检查**：`ruff check .` 覆盖 tests 与全部脚本（存量告警精确到文件配置）；mypy 从 5 个纯模块扩到 12 个（加入 `clippy_win`、`make_*`、`make_release_notes`、`bump_version`）。
- **覆盖率**：CI 单测以 branch coverage 运行，`coverage.xml` 上传 artifact，报告逐文件缺失；覆盖应用模块（排除 tests/构建/发布/素材脚本），当前基线阈值 `fail_under = 40`（本地实测 **50.1%**，后续逐步上调）。
- **真实托盘回归入 CI**：新增 `tests/tray_smoke.py`：真实 pystray 创建、菜单镜像、点击穿透重建、签名未变跳过重建、置顶勾选同步、隐藏动作规则；与 `new_features_ui.py` 的菜单/键盘探针互补。
- **发布自动化**：Release notes 由 `make_release_notes.py` 从 `CHANGELOG.md` 提取并用于 `gh release create/edit`；winget 三份清单在发布流程中生成/校验后由 bot 自动提交到 main（含 rebase 重试，替代手工 pin hash commit）；新增 `bump_version.py` 统一更新 `APP_VERSION`、spec 重命名、README/测试/iss 版本引用（`make_release.py` 复用）；GitHub Actions 固定到 commit SHA（带版本注释）；构建来源证明使用 `actions/attest-build-provenance`（best-effort，不阻塞发布）。

### 验证
- 无桌面单测 **210 项**全过；`ruff check .`、mypy（12 模块）、branch coverage（阈值 40%）通过。
- 真实 Tk：smoke、13 个旧回归脚本（含 `TRAY MENU OK`、`SPEECH BUBBLE KEYBOARD OK`、`SETTINGS HUB KEYBOARD OK`）、26 张视觉基线通过。
- 真实 pystray：`tests/tray_smoke.py`（`TRAY SMOKE OK`）通过；打包、安装器、OTA E2E、winget 校验与发布流水线通过（Python 3.11/3.13 CI 与 3.11 构建）。

## [v0.2.24] — 2026-12-24（托盘菜单包含完整右键菜单）

### 改进
- **托盘右键菜单重做**：顶部保留「显示/隐藏 Clippy」与勾选式「点击穿透模式」开关，其后直接包含完整右键菜单（提醒、暂停提醒、定时日程、健康模式、待办清单、番茄钟、外观、窗口、设置、打招呼、提醒历史、重载台词包、关于、语言、退出）；子菜单、勾选项与单选项状态和右键菜单一致。
- **单一菜单来源**：`clippy_menu.build_tray_menu` 从当前 Tk 右键菜单生成纯数据快照，托盘动作在主线程通过 `menu.invoke` 复用右键菜单命令；在菜单重建、设置保存、点击穿透切换与托盘动作后自动刷新，避免托盘线程访问 Tk。
- **隐藏/穿透兜底**：从托盘选择完整菜单动作时，若宠物已隐藏会先显示宠物再执行（退出除外）；「显示/隐藏 Clippy」「点击穿透模式」快捷开关本身不改变可见性。旧「关闭点击穿透模式」「检查更新」托盘项由上述开关与完整菜单覆盖。
- **描述更新**：README / README.en 重写托盘说明；悬停状态与穿透提示改为指向托盘菜单的「点击穿透模式」；移除旧 `menu_clickthrough_off` 文案。
- **测试**：`tests/new_features_ui.py` 新增 `TRAY MENU OK`（托盘完整菜单与右键菜单逐项镜像、勾选状态、快捷开关回调、主线程调用 Tk 命令）；单测更新/新增托盘切换穿透、完整菜单动作、隐藏时先显示（退出除外）、刷新同步测试。

### 验证
- 无桌面单测、ruff、mypy 通过；真实 Tk smoke、13 个旧回归脚本（含 `TRAY MENU OK`）、26 张视觉基线通过；真实 pystray 托盘创建/重建/勾选同步验证；打包、安装器、OTA E2E、winget 与发布流水线通过。

## [v0.2.23] — 2026-12-24（菜单重组：喝水/锻炼提醒移入健康模式）

### 改进
- **右键「提醒」子菜单**：移除「喝水提醒 / 喝水提醒设置… / 锻炼提醒 / 锻炼提醒设置…」，保留「稍后提醒 / 安静时段 / 第二安静时段」。
- **右键「健康模式」子菜单**：接收上述 4 项，顺序为「一键开启/关闭健康模式 → 喝水提醒 → 喝水提醒设置… → 锻炼提醒 → 锻炼提醒设置… → 护眼提醒 → 护眼间隔」；原「提醒」与「健康模式」的功能、设置保存/热更新和健康模式一键开关行为不变。
- **菜单说明与测试**：README / README.en 的菜单说明同步更新；真实 Tk 回归 `new_features_ui.py` 断言提醒子菜单不再含喝水/锻炼项、健康模式子菜单包含 4 项且按「喝水 → 锻炼 → 护眼」排列。

### 验证
- 无桌面单测 206 项、ruff、mypy 通过；真实 Tk smoke、13 个旧回归脚本（含 `NEW FEATURES UI OK`）、26 张视觉基线通过；PyInstaller 构建、安装器、OTA E2E、winget 校验与发布流水线（Python 3.11 + Pillow 13.0.0）通过。

## [v0.2.22] — 2026-12-23（升级 Pillow 13.0.0 / Python 3.11）

### 依赖与构建环境
- **Pillow 12.3.0 → 13.0.0**：`requirements.txt` 固定 `Pillow==13.0.0`；Pillow 13 要求 Python ≥ 3.11。
- **Python 3.10 → 3.11**：CI / Release 的 `actions/setup-python` 升至 `3.11`；`pyproject.toml` 的 ruff `target-version = "py311"`、mypy `python_version = "3.11"` 同步。
- **源码运行说明**：README / README.en 注明需要 Python 3.11+，源码运行改用 `python -m pip install -r requirements.txt`（安装与 CI/构建一致的固定依赖）。
- **Dependabot**：保留 Pillow future major 的忽略规则（14+ 可能继续提高 Python 下限），13.x 的 minor/patch 仍可自动提示；更新注释说明当前已升级到 Python 3.11 / Pillow 13。

### 验证
- 在 **Python 3.11.9 + Pillow 13.0.0** 隔离环境中：206 项无桌面单测、ruff、mypy、smoke 冒烟、13 个 Tk 回归脚本、26 张视觉基线全部通过（Pillow 13 渲染结果与 12.3 基线逐像素一致）。
- PyInstaller 6.17.0 构建 onefile / onedir、安装程序、OTA 端到端自测、`winget validate` 与发布流水线通过；公开资产由 CI 的 Python 3.11 环境重新构建上传。

## [v0.2.21] — 2026-12-23（动作热键设置界面修复与重做）

### 修复
- **动作热键名称显示原始键（乱码）**：动作标签此前查 `acthot_<完整动作名>`（如 `acthot_pomo_toggle`），而内置翻译键是 `acthot_pomo` 等短名，导致 8 个动作里除「截图」外 7 行显示 `acthot_pomo_toggle`、`acthot_open_url` 等原始键。新增 `ACTION_LABEL_KEYS` 映射，统一输出正确中英文名称。
- **8 行内容与固定 6 行布局重叠**：旧 `_hotkey_layout` 固定 6 行高度，8 个动作时末两行与状态行、恢复默认/关闭按钮重叠。新增 `_action_hotkey_layout` 动态计算高度（目标动作占两行），状态行、提示行与按钮依次排在内容下方，不再重叠；`render_action_hotkeys_png` / `BubbleActionHotkeys` 同步使用该布局。

### 改进
- **新的动作热键设置气泡**（`BubbleActionHotkeys`）：逐行显示动作名称、当前热键（未设置显示「未设置」并置灰）与「修改」；「打开网址 / 打开程序/文件 / 运行脚本」额外显示「目标：…」当前值（未设置红色提示）和「设置目标」按钮。点击「设置目标」弹出输入气泡，校验通过后保存并自动回到动作热键设置，在状态行显示结果/脚本安全提示（校验失败会显示错误并返回设置）。
- **更清晰的操作与文案**：底部说明「修改后按下带修饰键的组合键；网址/程序/脚本点设置目标，未设目标不会执行」；「恢复默认」改为「清空热键」（仅清空动作热键、保留目标），清空后状态行提示；目标提示与文档路径更正为「窗口 → 动作热键」。
- **测试与视觉基线**：新增 `test_v0219.py` 标签映射/目标数据/动态布局与 PNG 渲染测试；`new_features_ui.py` 新增 `ACTION HOTKEY UI OK`（真实 Tk 打开设置、中文标签、组合键显示、「设置目标」→ 输入 → 自动返回并显示目标、清空热键）；`visual_regression.py` 新增 4 张动作热键设置基线（1x/1.25x/1.5x/2x），基线总数 22 → 26。

### 验证
- 无桌面单测 **206 项**全部通过；ruff、mypy 通过。
- 真实 Tk：smoke、`run_legacy_ui.py` 13 个脚本（含 `ACTION HOTKEY UI OK`）、26 张视觉基线通过；打包、OTA E2E、安装器构建与 winget 校验按发布流水线执行。

## [v0.2.20] — 2026-12-23（右键菜单层级优化）

### 界面
- **一级菜单直达**：将「暂停提醒」「定时日程」「健康模式」「待办清单」从「提醒」子菜单移到右键一级菜单，根菜单顺序为：提醒、暂停提醒、定时日程、健康模式、待办清单、番茄钟、外观、窗口……；「提醒」子菜单保留喝水/锻炼提醒与间隔、稍后提醒、安静时段及第二安静时段。
- **精简一级菜单**：移除根菜单中的「导出诊断包…」快捷项，改收进「设置」气泡菜单（提醒/番茄钟/窗口设置同一入口，功能保留）。

### 验证
- 无桌面单测 204 项全部通过（`tests/test_v028_plus.py` 更新设置菜单断言，确认 `diag` 在设置菜单内并触发导出）；ruff、mypy 通过。
- 真实 Tk 探针 `tests/new_features_ui.py` 新增 `MENU LAYOUT OK` 断言：根菜单前五项与顺序、提醒子菜单不再包含四项、导出诊断不在根菜单；`run_legacy_ui.py` 13 个脚本全部通过。
- 视觉回归 22 张基线、smoke 测试通过；CI/Release 流水线按既有门禁执行。

## [v0.2.19] — 2026-12-23（S/M 优化全量 + 日程/待办/健康/动作热键/主题/台词包/安装器）

### S 级优化
- **S1 测试提速**：`clippy_update_helper.write_update_helper` 的等待/重试参数可注入（`wait_poll` / `launch_grace` / `launch_retry` / `explorer_fallback`），默认值保持生产行为；`tests/test_helper_sim.py` 通过 `FAST` 参数 + 精确清理把全量 168 项测试从约 64 s 降到约 20 s（含新测试后 204 项约 22 s）。
- **S2 托盘隐藏暂停动画**：`_step` 在 `_tray_hidden` 或锁屏时直接返回；托盘重新显示/唤醒后 `_resume_after_unhide` 自动续播或回到待机。
- **S3 日志与诊断导出**：在既有 1 MiB 轮转（`pet_diag.log` → `.1`）基础上新增「导出诊断信息…」：zip 内含版本/平台/路径/DPI、脱敏设置（提醒历史剔除、自定义提示音只留文件名、镜像 URL 去凭据）与诊断日志。
- **S4 皮肤失败关闭 + 镜像/重试**：下载必须带预期 SHA256（asset digest 优先，其次 `SHA256SUMS.txt`，缺失即报错）；哈希不符清除坏文件重下一次；下载与校验文件均支持镜像回退。
- **S5 更新检查 ETag/镜像/缓存**：`_fetch_release_latest` 记忆 ETag，请求带 `If-None-Match`，304 复用内存缓存；直连失败回退 `<mirror>/<api-url>`；全部失败直接报错，不回退过期缓存。

### M 级优化
- **M6 继续拆分主文件**：新增 `clippy_reminders.py`（提醒/番茄钟/健康/护眼/日程/待办约 590 行）、`clippy_actions.py`（动作热键约 290 行）、`clippy_session.py`（锁屏/唤醒监听约 180 行）、`clippy_menu.py`（右键菜单约 270 行）；主文件从 5000+ 行降回约 4800 行，旧入口以薄包装/导出保持兼容。
- **M7 视觉回归**：新增 `tests/visual_regression.py`，覆盖 1.0x / 1.25x / 1.5x / 2.0x 的消息气泡、设置气泡、右键菜单、文本输入、快捷键气泡及深色/浅色主题（共 22 张基线）；CI 与 Release 均执行。
- **M8 OTA 端到端自测**：新增 `tests/ota_e2e.py`，在真实打包 exe 上验证 onefile 版本化升级成功、原地覆盖失败回滚（恢复旧 exe + 写 `update_failed.txt` + 清锁）与 onedir 就地更新；CI/Release 接入。
- **M9 onedir 就地更新**：目录版不再只是提示下载页：下载 `-windows-dir.zip` → 强制哈希校验 → 安全解压（防 Zip Slip）→ `clippy_update_helper.write_dir_update_helper` 等待旧进程退出、备份旧 exe/`_internal`、robocopy 新文件、启动校验；成功清理旧版与旧备份，失败回滚并写失败标记/清锁。已用真实 onedir 构建 E2E 验证。
- **M10 会话事件恢复**：新增 Win32 `SessionListener`（message-only 窗口 + `WTSRegisterSessionNotification` / `RegisterSuspendResumeNotification`）；锁屏/挂起暂停提醒与渲染，恢复后按实际挂起时长顺延 `pomo_end_ts`、重启番茄钟、重排全部提醒、刷新 DPI/全屏检测并续播动画；启动/退出清理监听线程。
- **M11 质量门禁**：ruff 规则升级为 `E9 + F + B` 并覆盖全部运行/构建脚本；新增 mypy 配置与依赖，对 5 个纯逻辑模块（设置/OTA/提示音/更新辅助/会话）严格检查；新增 Dependabot（pip + GitHub Actions）；CI/Release 接入 `mypy`。

### 新功能（路线图 1/2/4/5/6/8）
- **定时日程（1）**：每日/工作日/周末提醒，时间 `HH:MM` + 文案，最多 20 条；逐条开关/删除/清空；安静时段与 DND 期间静默顺延；跨午夜正确计算下一次触发。
- **待办清单（2）**：添加（最多 50 条）、完成/重新打开、清除已完成、清空、查看；完成播放开心动画；`待办` 与日程均可在菜单中直接操作并持久化。
- **自定义动作热键（4）**：8 类动作（番茄钟开关、提示音开关、DND 开关、截图、锁屏、打开网址、打开程序/文件、运行脚本）；独立热键映射与气泡配置；修饰键必填、与动画热键冲突检测；URL/本地文件/脚本扩展名校验与二次提示；未配置目标不执行。详见 `docs/action-hotkeys.md`。
- **健康模式与护眼（5）**：一键开启「喝水 45 分 + 锻炼 60 分 + 护眼 20 分」；护眼 20-20-20 提醒（20/30/45/60 分钟可选，支持稍后提醒），可单独开关。
- **安装程序与 winget（6）**：新增 `packaging/clippy_pet.iss` 与 `make_installer.py`（Inno Setup 6，每用户安装到 `%LOCALAPPDATA%\Programs\ClippyPet`，可选开机自启/桌面快捷方式，卸载清理快捷方式与自启）；新增 `make_winget_manifest.py` 生成三份清单并通过本地 `winget validate`；`packaging/winget/README.md` 说明上架 PR 流程（**未自动向上游提交**，需维护者从自己的 fork 发起 PR）。本次实测静默安装/卸载、开机自启注册与清理均正常。
- **台词包与气泡主题（8）**：`phrases_<lang>.json`（打招呼/喝水/锻炼/护眼列表，用户数据目录优先，文件/未知键/非法值忽略，最多 50 条）；右键「重载台词包」；主题 `classic`/`dark`/`light` 覆盖全部气泡、输入框、快捷键窗口与菜单；`docs/phrases.md` 与示例 JSON。

### 验证
- `python -m unittest discover -s tests`：**204 项全部通过**（新增 `tests/test_v0219.py` 36 项：设置校验、日程时间计算与触发、健康/护眼、待办、动作热键、主题/台词/诊断、会话事件、皮肤校验/重试、ETag/镜像、目录更新辅助成功与回滚）。
- `ruff check`（E9/F/B，运行+构建脚本）通过；`mypy`（5 个纯逻辑模块）通过。
- 真实 Tk：`tests/smoke_test.py`、`tests/run_legacy_ui.py`（13 个脚本，含 `new_features_ui.py`：真实锁屏消息、健康模式、日程、待办、主题、台词重载、脚本动作、输入气泡、诊断导出、监听线程退出）全部通过。
- 视觉回归：22 张基线在 1x–2x 与三主题下生成并比对通过。
- 打包与更新：真实 onefile/onedir OTA E2E 通过；Inno Setup 安装/卸载与注册表/快捷方式实测通过；winget 清单 `winget validate` 通过。
- CI/Release workflow 已更新：新增模块 ruff、mypy、视觉回归、OTA E2E、Inno Setup 安装与安装器构建、winget 清单生成、SHA256SUMS/上传资产包含 setup.exe。
- **未完成/限制**：winget 尚未提交至 `microsoft/winget-pkgs`（需用户 fork 并 PR）；项目未附 LICENSE 文件，winget 清单暂用 `License: Proprietary`；无代码签名证书时 Windows 仍可能提示 SmartScreen。

## [v0.2.18] — 2026-12-22（P0–P2 收尾 + 音量/提示音/提醒历史等体验迭代）

### 安全与正确性（P0）
- **点击穿透防卡死**：托盘不可用（`_tray is None`）时拒绝开启穿透并提示，避免没有关闭入口；托盘可用时仍由托盘菜单兜底关闭。
- **快捷键冲突不再顶掉设置窗口**：冲突提示改为显示在 `BubbleHotkeys` 气泡内部状态行，窗口与重新捕获流程保留；不冲突时正常保存并应用。
- **下载 416 与坏文件自动恢复**：`_download_to` 遇 416（旧 `.part` 已完整/比远端大）会清除 `.part` 从头重下一次；OTA 下载也保留 `.part` 支持续传，sha256 不匹配时丢弃坏文件自动重下一次，仍失败才提示。
- **跨显示器 DPI 实时刷新**：新增 `GetDpiForWindow`（Win32）检测 `_refresh_dpi`：跨不同缩放显示器移动或系统缩放变化时重算 `UI_SCALE`、重建宠物帧与缓存、按新尺寸重排窗口并重建菜单/缩略图；旧气泡收起避免残留错位。
- **`make_release.py --dry-run` 真正无副作用**：版本号、README/测试引用、spec 改名、CHANGELOG 插入仅在非 dry-run 时落盘；dry-run 只打印计划（已实测仓库 `git status` 前后一致）。

### 稳定性与体验（P1）
- **免打扰期间发现的更新不再丢失**：DND 中命中新版时记 `_ota_pending` 并保留托盘角标；退出全屏或从托盘重新显示后补发 OTA 气泡。
- **环境检测独立于托盘**：显示器热插拔重夹紧与 DPI 检测不再依赖托盘初始化成功；托盘不可用/失败时仍会执行。
- **气泡内 Tk 控件像素对齐**：`SettingsDialog` 数字 Entry 设为按 DPI 的显式像素宽高；`BubbleHotkeys` 组合键与状态 Label 移除字符宽度估算，按显式像素宽度和零内边距对齐渲染行。
- **设置目录只读回退**：exe 目录不可写（如 Program Files）时自动回退保存到 `%LOCALAPPDATA%\ClippyPet\settings.json` 并气泡提示一次；下次启动从用户目录读取。
- **单一主循环调度**：合并 tray(0.6s)/wake(0.8s)/环境与 DPI(1s)/DND(3s)/快捷键事件(120ms 主循环节拍) 到 `_main_tick` 一条 after 链，减少空闲唤醒；任一子任务异常都不会中断后续轮询。

### 架构、测试与发布（P2）
- 拆分纯逻辑模块：`clippy_settings.py`（设置校验、迁移读取、备份/原子写）、`clippy_update_helper.py`（OTA 安装脚本生成）、`clippy_sound.py`（提示音 WAV 合成）；主文件通过薄包装保持兼容。
- 移除 0.2.14 起无人调用的 `_safe_call` 死代码。
- 旧 Tk 回归脚本接入自动化：新增 `tests/run_legacy_ui.py` 顺序运行 12 个确定性旧脚本（缩略图/换肤/缓存/热键/番茄钟/退出/设置/待机/DND 置顶），接入 CI 与 Release workflow，CI/Release 的 ruff 清单同步新模块。
- `render_bubble_png` 接受 `body_w/body_h` 并让标题、输入框、按钮、尾巴随主体尺寸平移；新增像素测试验证默认/扩展 body 边界。
- **可选代码签名**：Release workflow 增加 `WINDOWS_CERT_PFX`（base64 .pfx）+ `WINDOWS_CERT_PASSWORD` Secrets 时的 Authenticode 签名步骤（未配置则跳过）；README 补充说明。

### 产品迭代（P3）
- **音量与自定义提示音**：右键 → 提示音新增音量 25%/50%/75%/100%（合成缓存按音量区分）及「选择自定义提示音（WAV）…」；文件缺失自动回退系统铃并告警。
- **托盘状态提示**：悬停提示随状态显示「免打扰中 / 提醒已暂停 / 点击穿透中 / 已隐藏」。
- **换肤缩略图放大**：皮肤菜单缩略图由 44×33 提升为按 DPI 放大的 58×44 基准，高 DPI 屏预览更清晰。
- **提醒历史**：右键「提醒历史」查看最近 6 条提醒/更新通知；后台保留最近 30 条（含时间/标题/正文）并持久化到设置。
- macOS 移植仍为后续独立专项（需 pyobjc 透明窗口/托盘/事件钩子验证，本次未包含）。

### 验证
- 168 个无头测试全部通过（新增 `tests/test_v0218.py` 21 个：托盘保护/快捷键冲突/416 续传/DPI 刷新/主循环/DND 待发 OTA/设置回退/音量与自定义音/历史/托盘状态/渲染几何）；ruff/py_compile 通过。
- 12 个旧 Tk 脚本经 `run_legacy_ui.py` 隔离环境全部通过；冒烟测试通过；真实 Tk 探测通过（1.5x 设置入口尺寸与隐藏、实时 DPI 重建、历史气泡、音量保存、托盘状态、菜单重建）。
- `make_release.py --dry-run` 实测零副作用。

## [v0.2.17] — 2026-12-22（高 DPI 气泡错位修复 + 全代码审计修 bug）

### 高 DPI 修复
- **气泡与助手错位**：`plan_tail_bubble` 方位判定/夹紧/尾巴对准改用物理尺寸（`body × UI_SCALE`），返回的逻辑尺寸不变；此前按逻辑尺寸摆放，高 DPI 下窗口实际更大，气泡会压住宠物（1.5x 实测重叠约 59px）且尾巴不指向宠物。
- **气泡文字/按钮错位**：引入 `_load_logic_font`（不随 DPI）专用于排版测量，`_load_font`（已放大）只用于渲染；修复多行文本行距、按钮文字居中、菜单项文字垂直居中、强调下划线长度等的双重缩放。中文无空格长句按字符换行，不再溢出气泡。
- **pet 帧在高 DPI 下不放大**：`_fix_edges` 原先仅在 `zoom != 1` 时缩放，zoom=1 + 150% DPI 时画布放大而帧未放大；改为按目标尺寸（`zoom × UI_SCALE`）判断。
- 设置气泡主体高度改为与实际内容一致（152），修复 v0.2.12 起窗口底部多出 48px、尾巴悬空的问题；BubbleInput 输入框高度随 DPI 缩放。

### 全代码审计修复
- **peedy 被绿边滤镜误删主体**：`_remove_green_fringe` 现在仅用于绿幕素材（`_is_green_screen`，如 rover），peedy（青色幕、绿色鹦鹉）等不再被清空 82% 像素。
- **设置对话框缺失 `hide()`**：为 BubbleInput / BubbleHotkeys / SettingsDialog 补齐；被更高优先级气泡替换、全屏免打扰、托盘隐藏、退出时能正确销毁并释放 grab，不再留下孤儿窗口。
- **一次性动画帧被 GC 后不显示**：不缓存的 PhotoImage 由 `_cur_img` 保活，修复换肤/退出等完整动画可能空白。
- **BubbleInput 按 Esc** 改走 `_cancel`（此前直接 destroy，不回一级设置菜单、不清理引用）。
- **番茄钟双重计时器**：工作阶段结束后 `_tick_pomodoro` 不再额外再排一个定时器。
- **点击穿透切换失败时状态回滚**，并新增失败提示文案；热点键重配/重启事件模式时不再因窗口类已注册而退化；唤醒时同步清除托盘隐藏状态、DND 期间不抢焦点；全屏检测/托盘/唤醒泵异常后仍续排；免打扰恢复时尊重托盘隐藏。
- **设置窗口替换旧气泡**：`_track_bubble` 先收起已有气泡，避免孤儿窗口；DND 隐藏对话框时不再因异常中断检测链。
- **安全**：皮肤 zip 解压拒绝 `..` 穿越、绝对路径与符号链接（Zip Slip）；`set_clickthrough` 补齐 `SetWindowPos` 参数类型。
- 翻译表去除重复 `btn_cancel` 键；`__all__` 合并（此前被后续赋值覆盖）；清理未用 import。
- `make_release.py` 改为先建 release 再逐个上传且重试（规避 gh 批量上传 404）；smoke 测试隔离旧设置文件，避免用户 DND 设置导致误报。

### 工程
- 新增 14 个回归测试；无头测试 147 个全部通过；150% DPI 真实 Tk 探测（宠物帧/气泡间距/8 个设置入口/隐藏）通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.17.spec` / `ClippyPet-v0.2.17-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.17-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.17-windows-dir.zip`（目录包，长期使用推荐），无需安装 Python。

## [v0.2.16] — 2026-12-22（高 DPI 下菜单与宠物大小平衡）

### 修复
- 高 DPI 屏上右键菜单过大、宠物过小：根因是 v0.2.13 对 Tk 原生菜单字体又乘了 `UI_SCALE`，而 Tk 在点→像素换算时已按系统 DPI 自动缩放，造成双重放大；同时宠物帧是显式像素，完全没随 DPI 缩放。
- 菜单字体不再手动乘 `UI_SCALE`（保持基准字号，由 Tk 自动缩放）；宠物帧尺寸改为 `zoom × UI_SCALE`，高分屏上视觉大小与 100% 屏一致。
- `__init__` 改用 `_set_ui_scale_value(_set_ui_scale(root))` 同步主模块与气泡模块的缩放值，确保宠物尺寸计算拿到正确的 DPI 系数。

### 工程
- 新增 2 个高 DPI 平衡回归测试（菜单字体不重复缩放、宠物随 DPI 缩放）；无头测试 137 个全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.16.spec` / `ClippyPet-v0.2.16-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.16-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.16-windows-dir.zip`（目录包，长期使用推荐），无需安装 Python。

## [v0.2.15] — 2026-12-22（修复点击穿透无法关闭）

### 修复
- 点击穿透模式开启后宠物不再接收鼠标事件，导致右键菜单无法再关闭穿透：托盘右键菜单新增「关闭点击穿透模式」入口，随时可关闭。
- 开启穿透时用气泡明确提示「可在托盘图标右键菜单关闭」（延长显示 6 秒）。
- `set_clickthrough()` 补齐 ctypes argtypes（64 位 HWND 安全），改用 `SetWindowLongPtrW` 返回值判断成败，并在改样式后调用 `SetWindowPos(SWP_FRAMECHANGED)` 确保立即生效。

### 工程
- 托盘菜单新增 2 个翻译键（中/英）；新增 2 个回归测试（托盘 action 关闭穿透、开启提示文案）；无头测试 135 个全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.15.spec` / `ClippyPet-v0.2.15-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.15-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.15-windows-dir.zip`（目录包，长期使用推荐），无需安装 Python。

## [v0.2.14] — 2026-12-22（全面优化：正确性、性能、架构、体验）

### 修复（P0）
- 统一错误包装 `_safe_call`：后台任务/单实例检查失败统一写日志与诊断，不再静默吞错。
- 气泡队列加过期机制：普通提醒排队超过 5 分钟自动丢弃，避免延迟弹出过期内容；OTA/带按钮提示不过期。
- `_MEI` 清理改用进程映像名核对，只保护确属本程序的存活实例，避免误删/误留。

### 性能（P1）
- 帧缓存命中/未命中统计写入退出诊断；一次性动画（Greeting/GoodBye）帧不再进缓存，减少污染。
- 降低空闲轮询频率：托盘 300→600ms、唤醒 400→800ms、热键泵 80→120ms、全屏检测 2000→3000ms。
- 皮肤下载保留 `.part` 断点续传（网络失败不再删除临时文件），取消时仍清理。
- README 明确推荐长期使用 onedir 目录包（免每次解压）。

### 架构（P2）
- 拆出 `clippy_bubble.py`（1252 行）：所有气泡类与渲染函数独立成模块，主文件从 5261 行降到 4229 行；外部 API 通过重新导出保持兼容。
- Release 工作流改为逐个上传资产并重试，规避 `gh release create` 批量上传偶发 404。
- 测试公共桩 `Scheduler`/`drain_until` 抽到 `tests/_helpers.py`。
- 新增 `pyproject.toml`（ruff 配置），CI 用 ruff 静态检查替代 pyflakes。

### 体验（P3）
- OTA 更新可用时托盘图标叠加红点角标，处理（更新/稍后/打开下载页）后自动清除。
- 显示器热插拔/分辨率变化后自动把宠物夹紧回可见区域。
- 新增右键「点击穿透模式」：开启后鼠标事件穿透到下层窗口。
- 提示音改用 attack + 指数衰减 + release 包络，消除首尾爆音（缓存版本升级为 `_v2.wav`）。

### 工程
- 全套测试 133 个全部通过；GUI 冒烟与各新功能探测通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.14.spec` / `ClippyPet-v0.2.14-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.14-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.14-windows-dir.zip`（目录包，长期使用推荐），无需安装 Python。

## [v0.2.13] — 2026-12-22（高 DPI 缩放适配）

### 修复
- 高分辨率屏（150%/200% 缩放）下右键菜单与设置气泡过小：新增 `UI_SCALE`（按主窗口实际 DPI 计算，96 DPI=1x，上限 2.5x），气泡字体、绘图坐标、Canvas 尺寸、点击热区、输入框位置统一按缩放系数放大；右键菜单字体同步放大。

### 工程
- 新增 4 个高 DPI 回归测试（字体缩放、渲染画布缩放、菜单字体、DPI→系数换算）；无头测试 132 个全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.13.spec` / `ClippyPet-v0.2.13-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.13-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.13-windows-dir.zip`（目录包），无需安装 Python。

## [v0.2.12] — 2026-12-21（设置选单改为气泡、设置对话框锚定宠物）

### 修复
- 二级设置对话框（喝水/锻炼/番茄钟/安静时段/稍后提醒/镜像/快捷键）点「取消」或关闭后，回到一级气泡设置菜单，不再停留在关闭状态。
- 设置界面统一纳管：所有设置对话框（含改版后的快捷键气泡）都纳入气泡体系（统一优先级、跟随拖动、免打扰隐藏、关闭回菜单），不再出现个别设置窗口游离在气泡体系之外导致的割裂。
- rover 皮肤绿边：rover 是绿幕素材（透明像素 RGB=(0,224,0)），61 帧残留不透明的淡绿像素，缩放后表现为绿边。已清理源素材（61 帧 / 1286 像素），并在运行时增加 `_remove_green_fringe()` 兜底，用户已下载的旧 rover 皮肤也会自动修正。
- 右键换肤菜单中未下载的皮肤显示该皮肤的真实外观缩略图（包内预置预览图），不再只是一个下载箭头图标，能直观看到下载的是什么。
- 系统托盘 Clippy 图标裁掉四周透明留白后放大，托盘里明显更大更清晰。

### 改进
- 「设置...」选单从普通 Tk 窗口改为 **Clippy 气泡菜单**（淡黄气泡 + 尾巴指向宠物，按「提醒 / 番茄钟 / 窗口与系统」分组竖排）；点击选项后菜单收起，对应的设置气泡对话框在同一宠物旁弹出，不再出现选单与对话框「脱节」。
- 设置对话框与消息气泡统一使用虚拟桌面摆放（多屏 / 非零屏幕原点 / 不同 DPI 下都紧贴宠物，不再偏到主屏或被错误夹紧）；镜像前缀输入也改为气泡式单行输入对话框。
- 快捷键设置窗口改为吸附在宠物旁显示（不再固定屏幕右侧角落）。

### 工程
- 新增 5 个回归测试（菜单布局与渲染、气泡输入渲染、虚拟桌面偏移摆放、设置选单为气泡菜单、镜像输入为气泡）；无头测试 118 个全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.12.spec` / `ClippyPet-v0.2.12-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.12-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.12-windows-dir.zip`（目录包），无需安装 Python。

## [v0.2.11] — 2026-12-21（皮肤下载位置、进度与缩略图修复）

### 修复
- **单文件形态皮肤存放位置**：onefile 版按需下载的皮肤改为解压到 exe 同目录的 `skins/<id>/`（exe 目录不可写时才回退 `%LOCALAPPDATA%\ClippyPet\skins`）；目录版（onedir）与源码运行仍使用用户数据目录；旧位置的已下载皮肤仍会被查找兼容。
- **切换皮肤卡在 0%**：下载时实时更新下载百分比；下载完成后先以同优先级显示 100% 并自动隐藏，随后切换皮肤。修复下载气泡（优先级 30）一直挡住 `skin_switched` 普通提示（优先级 10）导致界面永远停在 0% 的问题（实际已下载完成）；下载成功后清空该皮肤的缩略图缓存以便重建为真实缩略图。
- **未下载皮肤的右键菜单缩略图**：现在显示可见的占位缩略图（淡蓝圆角底 + 下载箭头），不再空白/全透明；下载后自动替换为真实缩略图。
- 皮肤 zip 校验优先使用 GitHub API 的 asset `digest`，缺失时回退 `SHA256SUMS.txt`。

### 工程
- 新增 6 个回归测试（单文件皮肤目录、旧目录兼容、占位缩略图、下载完成显示 100% 并切换等）；无头测试 113 个全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.11.spec` / `ClippyPet-v0.2.11-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.11-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.11-windows-dir.zip`（目录包），无需安装 Python。

## [v0.2.10] — 2026-12-21（托盘、快捷键设置、提醒增强与工程加固）

### 新增
- 系统托盘图标（pystray）：显示/隐藏宠物、检查更新、退出；托盘不可用时自动降级，不影响右键菜单。
- 快捷键设置窗口：对每个动作点击「修改」后直接按下新组合键（需含 Ctrl/Shift/Alt），带冲突检测与「恢复默认」；修改即保存并按需重新注册。
- **第二安静时段**（独立起止小时），与第一时段叠加生效；新增「设置...」中心窗口汇总常用设置入口。
- 外观菜单新增「重置窗口位置」。
- OTA 下载气泡新增「取消」按钮（取消后清理 `.part` 临时文件）；发现新版本时展示最多 3 行 Release notes 摘要。

### 修复
- `_sweep_stale_mei` 误删存活实例的 `_MEI` 目录：PyInstaller 6 命名为 `_MEI<父进程PID><级别数字>`（实机 PID 23176 → `_MEI231762`），原逻辑把 231762 当成 PID 判死；程序运行超过 1 小时后再启动会删除正在使用的临时目录，导致后续懒加载/换肤失败。现同时检查去掉末尾级别的 PID，并显式跳过本进程 `_MEIPASS`。
- 快捷键事件线程回调 `_hk_wndproc_cb` 缺少 `import ctypes`（收到热键时 NameError）；`_hwnd_is_fullscreen` 作为 staticmethod 误用 `self._rect_covers_monitor`（异常被吞导致部分全屏判定恒为 False）——均已修复。
- 清理 TR 中重复的 `btn_ok` 键。

### 工程
- 拆分 `clippy_win.py`（DPI / 虚拟桌面 / PyInstaller 环境清理 / `_MEI` 目录名解析），与 `clippy_ota.py`、CLIPPY 主体分层。
- `settings.json.bak` 仅在原文件为有效 JSON 时写入；`pet_diag.log` 超过 1 MiB 时启动轮转为 `.1`。
- 固定依赖 `requirements.txt`（Pillow 12.3.0 / pystray 0.19.5 / PyInstaller 6.17.0 / pyflakes 4.0.3）。
- GitHub Actions：CI 增加 pyflakes、单元测试、GUI 冒烟、打包 exe 启动并校验 `pet_diag.log`；Release 工作流支持 release 已存在时用 `gh release upload --clobber` 幂等更新；修复 `VirtualScreenTests` 在 Windows runner（1024×768）上的假失败。
- `make_release.py` 复用 `make_artifacts.package()`，去除重复打包逻辑；打包包含 `clippy.ico`（托盘图标）与 pystray hidden imports。
- 新增回归测试（_MEI 误删保护、第二安静时段、快捷键冲突、下载取消、更新说明摘要、日志轮转等）；无头测试 107 个全部通过。

### 下载
Windows 用户下载 `ClippyPet-v0.2.10-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.10-windows-dir.zip`（目录包），无需安装 Python。

## [v0.2.9] — 2026-12-21（修复升级后 Failed to load Python DLL）

### 修复
- OTA 辅助脚本与启动的子进程清除 PyInstaller onefile 注入的环境变量（`_PYI_APPLICATION_HOME_DIR` / `_PYI_PARENT_PROCESS_LEVEL` / `_PYI_ARCHIVE_FILE` / `_MEIPASS` 等）。此前从旧版本点击「立即更新」后，新 exe 会继承旧实例的子进程环境变量，被 bootloader 误判为旧 `_MEI` 的子进程而不解包，直接加载已被清理的旧 `_MEI` 目录，弹出 “Failed to load Python DLL ... 找不到指定的模块”。
- 修复后 v0.2.9 及之后的自动更新重启不再受该问题影响。注意 v0.2.7 / v0.2.8 旧客户端内置的 helper 没有这段清理：从旧版升级到 v0.2.9 时若仍出现该对话框，关闭对话框后手动启动一次新版本即可（文件已成功替换，内容为 v0.2.9），之后自动更新正常。

### 工程
- 新增 2 个环境清理回归测试（`tests/test_v028_plus.py`），无头测试套件 98 个全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.9.spec` / `ClippyPet-v0.2.9-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.9-windows.zip`（单文件 onefile，OTA 升级目标）或 `ClippyPet-v0.2.9-windows-dir.zip`（目录包），无需安装 Python。








## [v0.2.8] — 2026-12-21（OTA 可靠性、体验与工程全面改进）

### 新增
- OTA 更新强化：单实例唤起（再次启动通过命名事件唤起已运行实例）、皮肤按需下载（onefile 只内置默认皮肤，其余皮肤从 Release 按需下载并校验 SHA-256）、菜单可设置更新镜像前缀与自动检查间隔（6/12/24h）、OTA 气泡展示 Release notes 首行、检查失败区分网络/限流文案。
- 提醒增强：安静时段（可设置起止小时，跨午夜）、临时暂停（30 分钟 / 1 小时 / 2 小时 / 恢复）、稍后提醒时长可配置（1–180 分钟，默认 10）。
- 窗口位置持久化：拖动结束保存坐标，下次启动恢复并夹紧到虚拟桌面；无有效坐标时仍回到底部右侧。
- 气泡优先级队列：高优先级提示（OTA、带按钮的喝水/锻炼提醒、番茄钟完成）不会被普通 toast 顶掉，低优先级消息排队等待显示。
- 快捷键改为 RegisterHotKey 事件驱动（空闲零轮询），注册失败自动回退轮询；Per-monitor DPI awareness + 多屏虚拟桌面摆放。
- 社区翻译覆盖：exe 目录或用户数据目录放 `tr_<lang>.json` 即可覆盖内置字符串。

### 修复
- OTA 辅助脚本加固：等待所有同名进程退出（修复 bootloader 父/子进程竞态导致的 `Failed to load Python DLL`）、覆盖重试 3 次、`install.lock` 互斥与失败路径清理、`start` 失败时改 explorer 启动再校验、仍失败写 `update_failed.txt` 并由下次启动提示；原地覆盖升级增加 `.bak` 回滚与 `install.log` 日志，版本命名升级在新进程成功后清理旧 exe 并把自启项改指新路径。
- OTA 下载与校验：断点续传（206 追加 / 200 重下）、`Content-Length` 完整性检查、优先校验 GitHub API asset `digest`、下载地址限定 HTTPS GitHub 域、缺少校验值（digest 与 SHA256SUMS 都没有）时拒绝安装、校验错误统一提示。
- 自动检查记录检查日期（发现新版未处理时不会每次启动都重查重弹）；下载中手动点「检查更新」提示「正在下载更新」而不是「正在检查」。
- 启动清理残留 `_MEI*` 解包目录、残留 `install.lock`、单帧动画崩溃；资源加载失败给出友好对话框与诊断日志；未捕获异常写诊断日志。
- 设置保存前备份为 `settings.json.bak`，`settings.json` 损坏时自动读取备份恢复。

### 工程
- 拆分 OTA 纯逻辑到 `clippy_ota.py`（版本比较 / 资产选择 / 下载 / 校验 / 错误分类），`clippy_pet.py` 重新导出保持兼容。
- PyInstaller spec 排除未使用的 numpy/scipy/pandas/matplotlib，缩小体积、加快 onefile 启动。
- 发布：onefile 单文件 + onedir 目录包双包，`make_release.py` 本地一键发布，`make_artifacts.py` 供 CI 打包；新增 GitHub Actions `ci.yml`（无头测试 + GUI 冒烟）与 `release.yml`（打 tag 自动构建并发布 Release）。
- 统一诊断日志 `%LOCALAPPDATA%\ClippyPet\pet_diag.log`（另写 exe 同目录）；新增 20 个回归测试（`tests/test_v028_plus.py`），无头套件 96 个全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.8.spec` / `ClippyPet-v0.2.8-dir.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.8-windows.zip`（单文件 onefile，双击即用、OTA 升级目标）或 `ClippyPet-v0.2.8-windows-dir.zip`（目录包，启动免解包），无需安装 Python。


## [v0.2.7] — 2026-12-20（OTA 自动更新）

### 新增
- OTA 更新：检查 GitHub Release 最新版本，一键下载并安装（后台线程下载、`.part` 原子写入、SHA256SUMS 哈希校验、辅助脚本覆盖 exe 后自动重启）。
- 右键菜单新增「检查更新」（手动检查必有结果气泡）与「自动检查更新」开关（每日一次，随 settings.json 持久化）。
- 专用 OTA 提醒气泡：蓝色标题 + 主题色下划线，「立即更新 / 下载页 / 以后再说」三按钮；「以后再说」按版本记住、不再打扰；免打扰期间不自动弹窗；源码运行环境自动改为引导下载页。

### 工程
- 新增 14 个 OTA 回归测试（`tests/test_ota.py`，纯逻辑、无桌面、无真实网络），无头测试套件扩充到 39 个，全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.7.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.7-windows.zip`，解压后运行 `ClippyPet-v0.2.7.exe`，无需安装 Python。

## [v0.2.6] — 2026-12-16（配置便携化、提示音与拖动改进）

### 配置
- `settings.json` 改为保存在 **exe / 脚本同目录**：便携、随程序走，移动程序或多开时配置不再分散；首次启动自动从 `%LOCALAPPDATA%\ClippyPet\` 迁移旧配置（旧文件保留）。

### 新增
- 提示音：喝水 / 运动 / 番茄钟的柔和合成提示音（WAV 内存生成，无需外部音频文件），设置中可开关。
- 拖动宠物时消息气泡跟随移动。

### 修复
- 单帧退出/切换动画的崩溃；语义动画缺失时回退 idle，不再卡住动画引擎。

### 工程
- 19 个手动测试脚本移入 `tests/` 并修正导入；无头回归测试扩充到 23 个，全部通过。
- 打包 spec 随版本号改名（`ClippyPet-v0.2.6.spec`）。

### 下载
Windows 用户下载 `ClippyPet-v0.2.6-windows.zip`，解压后运行 `ClippyPet-v0.2.6.exe`，无需安装 Python。

## [v0.2.5] — 2026-09-19（稳定性与性能优化）

- 保护换肤、退出动画，避免双击或提醒覆盖完成回调；皮肤加载失败时恢复旧皮肤。
- 修复提醒气泡中关闭提醒未保存的问题，并取消已关闭提醒的计时器。
- 快捷键改为 Tk 主线程 15 ms 轮询，仅启用时运行，并修复修饰键释放后的状态重置。
- 配置增加类型与范围校验、原子保存和轮转错误日志。
- 帧缓存增加 64 MiB RGBA 像素预算，同时保留最多 200 帧限制，降低大倍率缩放内存占用。
- 统一素材生成与加载路径，发布包排除原始、备用和 HD 中间素材。
- 全屏免打扰时暂停动画加载和绘制，隐藏已有气泡；计时继续，退出全屏后恢复动画。

### 配置迁移
配置和日志现在保存到 `%LOCALAPPDATA%\ClippyPet\`。首次启动会读取并迁移 exe / 源码目录中的旧 `settings.json`，旧文件保留。

### 下载
Windows 用户下载 `ClippyPet-v0.2.5-windows.zip`，解压后运行 `ClippyPet-v0.2.5.exe`，无需安装 Python。

### 验证与限制
新增 14 个隔离回归测试及原有 18 个 Windows/Tk 测试通过。64 MiB 是帧像素预算，不是整个进程内存上限；快捷键仍使用轮询，极短按键或 UI 繁忙时可能漏采样。

## [v0.2.4] — 2024-09-04（修复与打磨）

### 修复
- **完整进入/退出动画**：启动、退出、皮肤切换保留完整 Greeting/GoodBye 动画，
  不再被 5 秒超时保险截断成简化版（仅保留 30 秒极长兜底防卡死）。
- **开机自启动修复**：打包版（onefile）自启动命令改为直接指向 exe 本身，
  原来误用 `__file__`（指向一次性临时解压目录），注册表值会失效。
- **气泡尾巴对中**：消息气泡/设置对话框的三角尾巴改用 Clippy 实际窗口尺寸
  对中（适配默认 150% 缩放），不再偏离中心。
- **全屏免打扰轮询链可取消**：关闭免打扰或退出程序时取消已排程的检测，
  退出动画期间不再被 `withdraw()` 吞掉。

### 优化
- TR 文案全面清理符号/emoji（菜单、气泡、按钮、番茄钟提示），
  无字体方框、无清洗后残留空格。
- 字体按字号模块级缓存，弹气泡/对话框不再重复加载 TTF。

### 行为不变
- 功能与交互不变（提醒 / 番茄钟 / 快捷键 / 换肤 / 拖拽 / 中英文）。

## [v0.2.3] — 2024-08-28（性能优化，功能不变）

- 启动内存大幅下降：惰性帧缓存 + LRU 上限 200 帧（峰值 ~50MB）。
- 6055 张精灵 PNG 无损压缩：素材体积 -38%。
- 全屏免打扰轮询：前台窗口未变化时跳过检测（消除每 2 秒 Win32 批量调用）。
- 换肤菜单缩略图缓存复用；动画同帧跳过重绘；快捷键轮询 150ms → 250ms。
- 待机动画恢复官方帧率（1.0x）。

## [v0.2.2] — 2024-08-24（onefile 单文件打包）

- 打包从 onedir（文件夹 + `_internal`）改为 **onefile 单 exe**（88MB，
  内嵌全部素材）；`settings.json` 持久化到 exe 旁，单文件可直接运行。
- 启动/退出/皮肤切换使用完整进入退出动画。
- 待机动画与官方 1:1（纯随机 idle，无去重池，官方帧时长）。
- 新增多条随机启动欢迎语。
- 默认缩放 150%；边缘抗锯齿；菜单/气泡无方框。

## [v0.2.1] — 2024-08（待机与体验演进）

- 待机动画重构：随机 idle 播放（先后采用池去重、穿插方案，最终对齐官方）。
- 交互动作播放完回待机；表演动作保留官方 branching/exitBranch 自然收尾。
- 全屏免打扰误判修复：排除桌面壳层/最大化窗口/隐藏窗口，支持多显示器。
- 气泡/设置对话框单图层渲染 + 色键透明。
