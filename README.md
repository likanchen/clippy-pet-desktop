# Clippy 桌面宠物

基于 **Office 2003 和 Microsoft Bob 中官方素材**的桌面宠物：喝水/锻炼/护眼提醒、定时日程、待办清单、番茄钟、全局快捷键动画与自定义动作热键、10 款官方角色换肤、三套气泡主题。所有动画逐帧还原原版，动作自然衔接。

> [English](README.en.md) | 简体中文

## 🤖 开发说明

本项目使用 **DeepSeekV4-Flash-0731** vibe coding。

## ✨ 功能

### 🐱 换肤（10 款官方角色）

![皮肤样式](docs/images/skins_preview.png)

- 素材来自 [clippyjs/clippy.js](https://github.com/clippyjs/clippy.js) 官方 `agents/` 目录，共 10 个角色：**Clippy**（经典回形针）、Merlin（巫师）、Genie（神灯）、Bonzi（猩猩）、Peedy（鹦鹉）、Rover（小狗）、Links（猫咪）、Rocky（摇滚）、F1（车手）、Genius（天才）
- 右键菜单「换肤」：每个皮肤带**缩略图预览**（按 DPI 放大，高分屏更清晰），勾选当前皮肤
- **换肤过渡动画**：旧皮肤播放「再见」→ 新皮肤播放「打招呼」→ 自然回待机
- **皮肤专属表演动作菜单**：只显示该皮肤有真实动画的动作（如 Rover 动作集最小，菜单自动精简）
- 各皮肤动画名差异大，语义映射自动回退（如 Rover 无 `Save` 用 `Money`），保证所有皮肤都能表演

### 💧 提醒
- **喝水提醒**：默认 45 分钟（可在设置中改间隔），`Alert` 动画 + 原版黄色气泡 + 响铃
- **锻炼提醒**：默认 60 分钟，`GetAttention` 动画 + 气泡
- 右键菜单可**开关**、**设置间隔**（Clippy 风格气泡对话框）、设置稍后提醒时长（1–180 分钟）
- **安静时段**：可设置跨午夜的起止小时（如 22 时–8 时），时段内提醒静默顺延；也可临时暂停 30 分钟 / 1 小时 / 2 小时
- **第二安静时段**：可再加一段独立安静区间（如 12–13 时），与第一时段叠加生效
- **提醒历史**：右键「提醒历史」查看最近 6 条提醒/更新通知（保留最近 30 条，重启不丢）
- **定时日程**：右键「定时日程」可添加每日 / 工作日 / 周末提醒（时间 `HH:MM` + 内容，最多 20 条），支持逐条开关、删除、清空；到点在桌面气泡提醒并播放 `Alert`
- **健康模式**：一键开启「喝水 45 分 + 锻炼 60 分 + 护眼 20 分」；护眼提醒遵循 20-20-20 法则（默认每 20 分钟，可选 20/30/45/60 分钟），支持稍后提醒
- **待办清单**：右键「待办清单」添加待办（最多 50 条）、完成 / 重新打开 / 清除已完成 / 查看；全部完成时会播放开心动画
- 全屏免打扰期间静默跳过、顺延到下一周期
- 锁屏 / 睡眠唤醒后自动重排全部提醒、校正番茄钟剩余时间并刷新 DPI 与窗口位置

### 🍅 番茄钟
- 默认 25 分钟工作 + 5 分钟休息（可设置 1~180 分钟）
- 工作播 `Thinking`、最后 1 分钟播 `Writing`、完成播 `Congratulate`、休息播 `IdleSnooze`——每个动画**播一次自然回待机**（不再无限循环）

### ⌨ 全局快捷键动画
- 按下快捷键时宠物播放对应动画（**只观察不拦截**，其他程序照常收到按键）：
  | 快捷键 | 动作 |
  |---|---|
  | Ctrl+S | 保存 |
  | Ctrl+P | 打印 |
  | Ctrl+F | 查找 |
  | Ctrl+Shift+M | 发邮件 |
  | Ctrl+Delete | 删除 |
  | Ctrl+Shift+P | 处理中 |
- 右键「⌨全局快捷键动画」开关（默认关闭）；动画有超时保险，不会无限播放

### 🎯 自定义动作热键
- 右键「窗口 → 动作热键」启用全局动作热键，并分别为 8 类动作配置组合键：
  番茄钟开关、提示音开关、全屏免打扰开关、截图（Win+PrintScreen）、锁屏、打开网址、
  打开程序/文件、运行本地脚本（`.bat` / `.cmd` / `.ps1`）
- 设置气泡逐行显示动作名称与当前热键（未配置显示「未设置」）；需要目标的三类动作会额外显示
  当前目标与「设置目标」按钮，可直接录入/校验并自动回到设置窗口；支持「清空热键」与操作提示
- 组合键必须带修饰键；与动画热键冲突时在气泡内提示并保留窗口；未配置目标或目标非法
  时不会执行；脚本目标会额外提示确认
- 详见 [docs/action-hotkeys.md](docs/action-hotkeys.md)

![动作热键设置](docs/images/action_hotkeys.png)

### 🖥 显示控制
- **显示在最前**（置顶，默认开）
- **全屏免打扰**：检测到真全屏应用（视频/游戏/演示）时自动隐藏宠物并静默提醒，退出全屏自动恢复；**优先级高于置顶**——全屏时即使置顶也隐藏（含 Chrome F11 全屏）
- **开机自启动**（HKCU 注册表，用户级免管理员）
- **调整大小**：100% ~ 400%
- **记住窗口位置**：拖动结束后保存坐标，下次启动恢复并夹紧到当前多屏虚拟桌面内
- **高 DPI 与多屏**：Per-monitor DPI awareness；气泡始终贴近宠物真实所在屏幕；在多块不同缩放的显示器间移动或系统缩放变化时自动重算尺寸、重建帧与字体
- **气泡主题**：外观 → 气泡主题可选经典淡黄 / 深色 / 浅色，消息、设置、输入、快捷键气泡与右键菜单统一生效
- **托盘隐藏时暂停动画**：隐藏宠物后不再驱动逐帧绘制，从托盘或唤醒恢复时自动继续

### 🌐 其他
- **中英文菜单切换**
- **提示音**：内置铃音可选，支持**音量调节（25%~100%）**和**自定义 WAV 提示音**（右键 → 提示音）
- 左键拖动 / 双击惊讶 / 悬停挥手
- **退出效果**：播放当前皮肤的「再见」动画后退出
- **设置持久化**：所有设置自动保存到 exe/脚本同目录的 `settings.json`（另存 `.bak` 备份，损坏时自动恢复），重启保持
- **气泡优先级**：OTA 更新提示、带按钮的提醒与番茄钟完成提示不会被普通消息顶掉，普通消息自动排队
- **自动更新**：右键「检查更新」/「自动检查更新」，或设置 6/12/24 小时间隔与镜像前缀；OTA 气泡带「立即更新 / 下载页 / 以后再说」；下载中可取消
- **更新检查**：GitHub API 支持 ETag / `If-None-Match`（304 复用缓存）；直连失败时自动回退 API 镜像；全程不回退到过期缓存
- **皮肤下载校验**：优先使用 Release asset 的 SHA256 digest（缺失时取 `SHA256SUMS.txt`）；两者都拿不到则失败关闭；哈希不符自动清除并重下一次
- **onedir 版也支持自动更新**：下载 `-windows-dir.zip` → 校验 → 解压 → 辅助脚本等待旧进程退出 → 备份并就地替换 `_internal`/exe → 启动新版本校验；失败自动回滚旧版并写入失败标记，成功后清理旧版
- **诊断导出**：设置 →「导出诊断包…」生成 zip（版本/平台/路径信息 + 脱敏设置 + 轮转日志），自定义提示音只保留文件名、镜像地址去除凭据、不包含提醒历史
- **日志轮转**：诊断日志超过 1 MiB 自动轮转为 `.1`，避免无限增长
- **系统托盘**：**左键**托盘图标切换显示/隐藏（文案随状态显示「隐藏 Clippy」/「显示 Clippy」）；**右键**菜单顶部保留「点击穿透模式（快捷）」勾选开关，其后直接包含完整右键菜单（提醒 / 暂停提醒 / 定时日程 / 健康模式 / 待办清单 / 番茄钟 / 外观 / 窗口 / 设置等）。隐藏时选纯状态开关（置顶 / 免打扰 / 暂停提醒 / 健康模式 / 喝水 / 锻炼 / 护眼 / 提示音 / 更新间隔等）保持隐藏执行；需要界面或动画的动作（设置、打招呼、提醒历史、换肤、各设置对话框等）会先显示宠物，退出保持静默。托盘菜单只在状态或菜单结构变化时重建；悬停提示会显示当前状态（免打扰 / 提醒暂停 / 点击穿透 / 已隐藏）
- **设置中心与键盘操作**：气泡设置中心新增健康模式 / 护眼开关与动作热键设置入口；设置气泡菜单支持 `Tab` / `↑` `↓` 选择、`Enter` / `空格` 执行、`Esc` 关闭（带高亮框）；输入框、快捷键与设置对话框已支持 `Enter` 确认 / `Esc` 取消
- 待机动画自然化：每个待机动作展示 2.5~4.5 秒，经收尾帧优雅切换
- **台词包**：程序目录或用户数据目录放 `phrases_zh.json` / `phrases_en.json` 覆盖打招呼、喝水、锻炼、护眼文案；右键「重载台词包」即时生效，详见 [docs/phrases.md](docs/phrases.md)

## 🚀 运行

### 方式一：安装程序（推荐）
运行 `ClippyPet-v0.2.25-setup.exe`（Inno Setup，每用户安装到
`%LOCALAPPDATA%\Programs\ClippyPet`，无需管理员权限）：自动创建开始菜单快捷方式，
可选桌面快捷方式和开机自启；卸载可在「设置 → 应用」或开始菜单中完成。
安装版使用 onedir 目录结构，启动快且支持 OTA 自动更新。
winget 清单已生成并校验，见 [packaging/winget/README.md](packaging/winget/README.md)；
提交到 winget 社区仓库后即可 `winget install likanchen.ClippyPet`。

### 方式二：免安装包
- `ClippyPet-v0.2.25.exe`（onefile 单文件）：双击即用，**无需安装 Python**；适合便携
- `ClippyPet-v0.2.25-windows-dir.zip`（onedir 目录包）：解压即用，启动更快，支持 OTA 就地更新

### 方式三：源码运行
需要 **Python 3.11+**（Pillow 13.0.0 的最低 Python 版本要求）：
```bash
python -m pip install -r requirements.txt
python clippy_pet.py
```
或双击 `run_clippy-pet.bat`（无控制台窗口，经计划任务启动避免被终端清理）。

## 📖 使用

右键点击宠物弹出菜单，菜单结构如下：

![右键菜单](docs/images/context_menu.png)

一级菜单依次为：提醒、暂停提醒、定时日程、健康模式、待办清单、番茄钟、外观、窗口，以及设置、打招呼、提醒历史、重载台词包、关于、语言、退出。
- **提醒**：稍后提醒、安静时段、第二安静时段
- **暂停提醒**：暂停 30 分钟 / 1 小时 / 2 小时、恢复提醒
- **健康模式**：一键开启/关闭健康模式；喝水提醒/喝水提醒设置、锻炼提醒/锻炼提醒设置、护眼提醒/护眼间隔
- **定时日程 / 待办清单**：各自的操作子菜单（添加、开关、删除、完成/查看等）
- **番茄钟**：开始 / 停止 / 设置
- **外观**：表演动作（按皮肤过滤）、大小、换肤、气泡主题、重置窗口位置
- **窗口**：置顶、点击穿透、全屏免打扰、开机自启、全局快捷键动画与设置、动作热键、提示音与音量、自动检查更新/立即检查/镜像/更新间隔
- **设置**：提醒与番茄钟设置、快捷键、镜像、检查更新、重置位置、**导出诊断包…**
- **托盘菜单**：顶部为「隐藏/显示 Clippy」（左键默认项）与勾选式「点击穿透模式（快捷）」开关，后面直接包含上面这份完整右键菜单（含「立即检查更新」「退出」）；与右键菜单共用同一份声明式菜单树，子菜单与勾选/单选状态保持同步
- 其他：打招呼、提醒历史、重载台词包、关于、语言切换、退出

## 🛠 打包成 exe

```bash
python -m PyInstaller --noconfirm --clean ClippyPet-v0.2.25.spec
python -m PyInstaller --noconfirm --clean --distpath dist-dir ClippyPet-v0.2.25-dir.spec
python make_installer.py --require      # 需要 Inno Setup 6（ISCC.exe）
python make_winget_manifest.py          # 生成并本地校验 winget 清单
```
- 产物：`dist/ClippyPet-v0.2.25.exe`（onefile）、`dist-dir/ClippyPet-v0.2.25/`（onedir）、
  `dist/ClippyPet-v0.2.25-setup.exe`（安装程序，47 MB 左右）
- 生成图标：`python make_icon.py`（从 Clippy 第一帧生成 `clippy.ico`）
- 配置与轮转错误日志保存到 `%LOCALAPPDATA%\ClippyPet\`；首次启动会读取并迁移 exe / 源码目录中的旧 `settings.json`，旧文件保留。
- 质量门禁：`ruff check .`（E9/F/B，覆盖运行/构建脚本与 tests）、`mypy` 校验 12 个纯逻辑/脚本模块（`clippy_settings`、`clippy_ota`、`clippy_sound`、`clippy_update_helper`、`clippy_session`、`clippy_win`、`make_*`、`make_release_notes`、`bump_version`；Tk 应用模块逐步纳入）、branch coverage ≥ 40% 门槛、真实托盘回归 `tests/tray_smoke.py`、Python **3.11 + 3.13** 测试矩阵；Dependabot 每周检查 pip 依赖与 Actions。
- 发布自动化：CI 与 Release 共用 `test-suite.yml`；Release 自动从 `CHANGELOG.md` 提取 notes、构建并校验 winget 清单后由 bot 提交到 main、Actions 固定 commit SHA、附 best-effort 构建来源证明；本地版本升级用 `bump_version.py --version X.Y.Z`（`make_release.py` 复用）。

## 📁 项目结构

```
clippy-pet/
├── clippy_pet.py            # 主程序（窗口/动画引擎 + 快捷键/OTA/外观）
├── clippy_tray.py           # 系统托盘（图标/角标、菜单刷新、显隐/穿透、托盘动作泵）
├── clippy_ui_settings.py    # 设置中心气泡菜单与二级设置入口（健康模式/护眼/动作热键等）
├── clippy_reminders.py      # 提醒/番茄钟/健康模式/护眼/日程/待办（Mixin）
├── clippy_actions.py        # 自定义动作热键（目标校验/配置/执行）
├── clippy_menu.py           # 共享声明式菜单模型（Tk 右键菜单 + pystray 托盘菜单）
├── clippy_session.py        # 锁屏/睡眠/唤醒监听（独立线程）
├── clippy_settings.py       # 设置校验、迁移、原子写与备份
├── clippy_ota.py            # 更新检查（ETag/镜像/版本比较/摘要解析）
├── clippy_update_helper.py  # onefile/onedir OTA 辅助脚本生成
├── clippy_sound.py          # 提示音合成
├── clippy_bubble.py         # 气泡/菜单/输入/快捷键/设置 UI 与主题渲染
├── packaging/clippy_pet.iss # Inno Setup 安装脚本
├── make_installer.py        # 安装程序构建
├── make_winget_manifest.py  # winget 清单生成/校验
├── make_release_notes.py    # 从 CHANGELOG 提取当前版本 release notes
├── bump_version.py          # 统一版本号 bump（APP_VERSION/spec/README/测试/iss）
├── assets/
│   ├── <皮肤>/        # 10 款皮肤：frames/*.png 精灵帧 + animations.json
│   └── dl/skins/<皮肤>/     # 原始官方素材（agent.js + map.png）
├── extract_skins.py         # 皮肤素材提取脚本（从原始素材重建 assets/<皮肤>/）
├── ClippyPet-v0.2.25.spec   # PyInstaller 打包配置
├── ClippyPet-v0.2.25-dir.spec  # onedir 打包配置
├── make_icon.py             # exe 图标生成脚本
├── launch.py                # 后台启动器（计划任务方式，避免被终端清理）
├── run_clippy-pet.bat        # 无控制台启动脚本（经计划任务）
├── docs/                    # 截图、动作热键/台词包文档与台词包示例
├── packaging/winget/        # winget 清单与上架说明
└── tests/
    ├── test_*.py              # 无桌面回归测试（unittest，210 项）
    ├── smoke_test.py          # 桌面冒烟测试（素材/动画状态机/提醒/番茄钟）
    ├── visual_regression.py   # 1x–2x + 三主题视觉回归（26 张基线，含动作热键设置）
    ├── ota_e2e.py             # 真实 exe 的 OTA 端到端（onefile 成功/回滚 + onedir）
    ├── new_features_ui.py     # 新功能真实 Tk 回归（会话/日程/健康/待办/动作热键/主题/台词/设置中心键盘/诊断）
    ├── tray_smoke.py          # 真实 pystray 托盘回归（创建/重建/勾选同步/隐藏动作规则）
    └── *_test.py              # 其余 Windows/Tk 桌面测试（hotkey、dnd、换肤、frozen 等）
```

## ⚙️ 配置

所有设置通过菜单或提醒气泡修改后自动保存到**程序所在目录的 `settings.json`**（打包版为 exe 旁，源码运行为脚本旁；安装版在 `%LOCALAPPDATA%\Programs\ClippyPet`）。包含语言、皮肤、缩放、置顶、免打扰、快捷键与动作热键、提示声音、提醒间隔、护眼间隔、番茄钟时长、气泡主题、定时日程、待办清单等，按类型/范围校验后落盘。也可直接编辑该文件（需先退出程序）。旧版本存放在 `%LOCALAPPDATA%\ClippyPet\settings.json` 的设置会在首次启动时自动迁移；日志仍写入该目录的 `clippy.log` 与 `pet_diag.log`（>1 MiB 轮转）。

## 📦 素材来源

- 仓库：[clippyjs/clippy.js](https://github.com/clippyjs/clippy.js)（MIT License）
- 素材路径：`agents/<角色>/agent.js`（动画定义）+ `map.png`（精灵表）

## 性能与回归验证

- 换肤和退出动画拥有更高优先级，双击、提醒不会覆盖它们的完成回调；换肤资源加载失败会恢复旧皮肤。
- 快捷键在启用时由 Tk 主线程每 15 ms 轮询，关闭后取消轮询。极短按键或 UI 繁忙时仍可能漏采样。
- 帧缓存同时限制为最多 200 帧和 64 MiB RGBA 像素预算，缩放越大，缓存帧数越少；这不是整个进程的内存上限。
- 全屏免打扰时暂停动画加载和绘制、关闭已有气泡，提醒和番茄钟继续计时；恢复后继续动画。
- 托盘隐藏时 `_step` 直接返回，不产生逐帧解码/绘制；取消隐藏、唤醒或锁屏恢复时自动续播。
- 锁屏/睡眠计时不计入番茄钟工作时长：恢复时按实际挂起时长顺延 `pomo_end_ts`，并重排提醒与刷新 DPI/位置。
- 更新检查使用 ETag 缓存并支持 API 镜像；下载失败不会回退到旧缓存；皮肤包强制校验 SHA256（缺失即失败关闭）。
- 定时日程与待办上限分别为 20 / 50 条；设置校验会过滤非法时间、重复/越界星期与损坏条目。
- 素材生成和运行统一使用 `assets/<皮肤>/`。发布仅包含十款皮肤的 `frames/` 和 `animations.json`，不打包 `assets/dl/`、旧 `assets/skins/` 或 HD 中间产物。
- 配置按类型和范围校验，无效字段使用默认值；保存使用独立临时文件与原子替换，错误写入用户目录的 `clippy.log`。

无需桌面窗口的回归测试：

```bash
python -m unittest discover -s tests -v
python -m ruff check .
python -m mypy
python -m coverage run -m unittest discover -s tests
python -m coverage report -m
```

真实窗口/打包回归（需桌面会话，按顺序独立运行）：

```bash
python -X utf8 tests\smoke_test.py
python -X utf8 tests\tray_smoke.py         # 真实 pystray 托盘（创建/重建/勾选/隐藏动作规则）
python -X utf8 tests\run_legacy_ui.py       # 13 个 Tk 回归脚本（含新功能探针）
python -X utf8 tests\visual_regression.py   # 26 张 1x/1.25x/1.5x/2x + 主题基线
python -X utf8 tests\ota_e2e.py             # 需先构建 dist/ClippyPet-vX.exe（及 onedir）
```

`tests/` 下的 `*_test.py` 是 Windows/Tk 桌面测试，需逐个作为独立进程运行（如 `python tests\smoke_test.py`）。

## 双包与更新说明

- **双包**：`ClippyPet-v0.2.25-windows.zip` 为单文件 onefile 包（双击即用，支持版本化 exe OTA）；`ClippyPet-v0.2.25-windows-dir.zip` 为目录包（onedir，启动免解包、更快，支持就地 OTA）。**长期使用推荐目录包或安装程序**：onefile 每次启动都要解压约 24 MB 到临时目录，机械硬盘或低配机上首屏可能慢 2–4 秒；目录包解压一次即可，后续启动明显更快，皮肤下载也直接落在 exe 同目录。仅在你确实需要"单文件便携"时选 onefile。
- **安装程序**：`ClippyPet-v0.2.25-setup.exe`（Inno Setup）安装同样内容到 `%LOCALAPPDATA%\Programs\ClippyPet`，每用户安装、可选开机自启；卸载时清理开始菜单/桌面快捷方式与自启项。本地静默安装/卸载、静默安装下的自启注册与清理均已实测。
- **双包均可自动更新**：onefile 下载并替换版本化 exe；onedir 下载 `-windows-dir.zip`、校验并就地替换 `_internal`，失败回滚旧版并写 `update_failed.txt`。升级成功后自动清理旧版本 exe / 暂存目录。
- **更新镜像**：GitHub 不通时，在 `settings.json` 写镜像前缀，如 `"update_mirror": "https://ghproxy.net"`；更新检查在直连失败时回退到 `<mirror>/<api-url>`，下载与 `SHA256SUMS` 自动切镜像重试。
- **社区翻译**：exe 同目录（或用户数据目录）放 `tr_zh.json` / `tr_en.json` 可覆盖内置字符串；放 `phrases_zh.json` / `phrases_en.json` 可覆盖台词列表（见 [docs/phrases.md](docs/phrases.md)）。
- **winget**：清单见 `packaging/winget/`，本地已通过 `winget validate`；提交 upstream 需按 [packaging/winget/README.md](packaging/winget/README.md) 从个人 fork 发起 PR（未自动提交）。
- **签名提示**：包默认未签名；首次运行 SmartScreen/Defender 可能提示，选"仍要运行"或加白即可，与程序完整性无关。若仓库配置了 `WINDOWS_CERT_PFX`（base64 的 .pfx）与 `WINDOWS_CERT_PASSWORD` 两个 Secrets，release workflow 会在打包前自动做 Authenticode 签名。
