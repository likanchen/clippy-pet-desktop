# Clippy 桌面宠物

基于 **Office 2003 和 Microsoft Bob 中官方素材**的桌面宠物：喝水/锻炼提醒、番茄钟、全局快捷键动画、10 款官方角色换肤。所有动画逐帧还原原版，动作自然衔接。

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
- 全屏免打扰期间静默跳过、顺延到下一周期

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

### 🖥 显示控制
- **显示在最前**（置顶，默认开）
- **全屏免打扰**：检测到真全屏应用（视频/游戏/演示）时自动隐藏宠物并静默提醒，退出全屏自动恢复；**优先级高于置顶**——全屏时即使置顶也隐藏（含 Chrome F11 全屏）
- **开机自启动**（HKCU 注册表，用户级免管理员）
- **调整大小**：100% ~ 400%
- **记住窗口位置**：拖动结束后保存坐标，下次启动恢复并夹紧到当前多屏虚拟桌面内
- **高 DPI 与多屏**：Per-monitor DPI awareness；气泡始终贴近宠物真实所在屏幕；在多块不同缩放的显示器间移动或系统缩放变化时自动重算尺寸、重建帧与字体

### 🌐 其他
- **中英文菜单切换**
- **提示音**：内置铃音可选，支持**音量调节（25%~100%）**和**自定义 WAV 提示音**（右键 → 提示音）
- 左键拖动 / 双击惊讶 / 悬停挥手
- **退出效果**：播放当前皮肤的「再见」动画后退出
- **设置持久化**：所有设置自动保存到 exe/脚本同目录的 `settings.json`（另存 `.bak` 备份，损坏时自动恢复），重启保持
- **气泡优先级**：OTA 更新提示、带按钮的提醒与番茄钟完成提示不会被普通消息顶掉，普通消息自动排队
- **自动更新**：右键「检查更新」/「自动检查更新」，或设置 6/12/24 小时间隔与镜像前缀；OTA 气泡带「立即更新 / 下载页 / 以后再说」；下载中可取消
- **系统托盘**：显示/隐藏宠物、检查更新、退出；悬停提示会显示当前状态（免打扰 / 提醒暂停 / 点击穿透 / 已隐藏）；**快捷键设置窗口**可按新组合键修改；**外观 → 重置窗口位置**回到右下角
- 待机动画自然化：每个待机动作展示 2.5~4.5 秒，经收尾帧优雅切换

## 🚀 运行

### 方式一：直接运行 exe（推荐）
打包产物为 `dist/ClippyPet-v0.2.18.exe`（onefile 单文件），双击即可，**无需安装 Python**；单文件可直接运行。

### 方式二：源码运行
```bash
pip install pillow pyinstaller
python clippy_pet.py
```
或双击 `run_clippy-pet.bat`（无控制台窗口，经计划任务启动避免被终端清理）。

## 📖 使用

右键点击宠物弹出菜单，菜单结构如下：

![右键菜单](docs/images/context_menu.png)

喝水/锻炼提醒（开关 + 设置）、番茄钟（开始/停止/设置）、表演动作（按皮肤过滤）、换肤、打招呼、关于、显示在最前、全屏免打扰、开机自启、全局快捷键动画、语言切换、退出。

## 🛠 打包成 exe

```bash
python -m PyInstaller --noconfirm --clean ClippyPet-v0.2.18.spec
```
- 产物：`dist/ClippyPet-v0.2.18.exe`（onefile，内嵌全部皮肤素材）
- 生成图标：`python make_icon.py`（从 Clippy 第一帧生成 `clippy.ico`）
- 配置和轮转错误日志保存到 `%LOCALAPPDATA%\ClippyPet\`；首次启动会读取并迁移 exe / 源码目录中的旧 `settings.json`，旧文件保留。

## 📁 项目结构

```
clippy-pet/
├── clippy_pet.py            # 主程序（动画引擎 + 提醒 + 番茄钟 + 快捷键 + 菜单）
├── assets/
│   ├── <皮肤>/        # 10 款皮肤：frames/*.png 精灵帧 + animations.json
│   └── dl/skins/<皮肤>/     # 原始官方素材（agent.js + map.png）
├── extract_skins.py         # 皮肤素材提取脚本（从原始素材重建 assets/<皮肤>/）
├── ClippyPet-v0.2.18.spec   # PyInstaller 打包配置
├── make_icon.py             # exe 图标生成脚本
├── launch.py                # 后台启动器（计划任务方式，避免被终端清理）
├── run_clippy-pet.bat        # 无控制台启动脚本（经计划任务）
└── tests/
    ├── test_optimizations.py  # 无桌面回归测试（unittest，23 项）
    ├── smoke_test.py          # 桌面冒烟测试（素材/动画状态机/提醒/番茄钟）
    └── *_test.py              # 其余 Windows/Tk 桌面测试（hotkey、dnd、换肤、frozen 等）
```

## ⚙️ 配置

所有设置通过菜单或提醒气泡修改后自动保存到**程序所在目录的 `settings.json`**（打包版为 exe 旁，源码运行为脚本旁；含语言、皮肤、缩放、置顶、免打扰、快捷键开关、提示声音、提醒间隔、番茄钟时长等）。也可直接编辑该文件（需先退出程序）。旧版本存放在 `%LOCALAPPDATA%\ClippyPet\settings.json` 的设置会在首次启动时自动迁移；日志仍写入该目录的 `clippy.log`。

## 📦 素材来源

- 仓库：[clippyjs/clippy.js](https://github.com/clippyjs/clippy.js)（MIT License）
- 素材路径：`agents/<角色>/agent.js`（动画定义）+ `map.png`（精灵表）

## 性能与回归验证

- 换肤和退出动画拥有更高优先级，双击、提醒不会覆盖它们的完成回调；换肤资源加载失败会恢复旧皮肤。
- 快捷键在启用时由 Tk 主线程每 15 ms 轮询，关闭后取消轮询。极短按键或 UI 繁忙时仍可能漏采样。
- 帧缓存同时限制为最多 200 帧和 64 MiB RGBA 像素预算，缩放越大，缓存帧数越少；这不是整个进程的内存上限。
- 全屏免打扰时暂停动画加载和绘制、关闭已有气泡，提醒和番茄钟继续计时；恢复后继续动画。
- 素材生成和运行统一使用 `assets/<皮肤>/`。发布仅包含十款皮肤的 `frames/` 和 `animations.json`，不打包 `assets/dl/`、旧 `assets/skins/` 或 HD 中间产物。
- 配置按类型和范围校验，无效字段使用默认值；保存使用独立临时文件与原子替换，错误写入用户目录的 `clippy.log`。

无需桌面窗口的回归测试：

```bash
python -m unittest discover -s tests -v
```

`tests/` 下的 `*_test.py` 是 Windows/Tk 桌面测试，需逐个作为独立进程运行（如 `python tests\smoke_test.py`）。

## 双包与更新说明

- **双包**：`ClippyPet-v0.2.18-windows.zip` 为单文件 onefile 包（双击即用、OTA 升级目标）；`ClippyPet-v0.2.18-windows-dir.zip` 为目录包（onedir，启动免解包、更快）。**长期使用推荐目录包**：onefile 每次启动都要解压约 24 MB 到临时目录，机械硬盘或低配机上首屏可能慢 2–4 秒；目录包解压一次即可，后续启动明显更快，皮肤下载也直接落在 exe 同目录。仅在你确实需要"单文件便携"时选 onefile。
- **更新镜像**：GitHub 不通时，在 `settings.json` 写镜像前缀，如 `"update_mirror": "https://ghproxy.net"`，下载自动切镜像重试。
- **社区翻译**：exe 同目录（或用户数据目录）放 `tr_zh.json` / `tr_en.json` 可覆盖内置字符串。
- **签名提示**：包默认未签名；首次运行 SmartScreen/Defender 可能提示，选"仍要运行"或加白即可，与程序完整性无关。若仓库配置了 `WINDOWS_CERT_PFX`（base64 的 .pfx）与 `WINDOWS_CERT_PASSWORD` 两个 Secrets，release workflow 会在打包前自动做 Authenticode 签名。
