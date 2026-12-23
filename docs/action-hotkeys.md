# 自定义动作热键

右键菜单 → 「外观」→「动作热键」：

- **启用动作热键（全局）**：与动画热键共用同一个 Win32 全局热键线程；关闭后注销全部热键。
- **配置动作热键…**：气泡式快捷键设置，点「修改」后按下新组合键；必须包含至少一个修饰键
  （Ctrl / Alt / Shift / Win），与动画热键启用时的组合冲突会提示并拒绝。
- **设置目标**：仅 `open_url` / `open_app` / `run_script` 需要目标；未设置时触发会提示先设置。

| 动作（内部 id） | 说明 | 目标 |
|---|---|---|
| `pomo_toggle` | 开始 / 停止番茄钟（运行中再按即停止） | 无 |
| `mute_toggle` | 打开 / 关闭提示音 | 无 |
| `dnd_toggle` | 切换全屏免打扰（手动开启 / 关闭） | 无 |
| `screenshot` | 发送 Win+PrintScreen 截图快捷键（由系统截图工具接管） | 无 |
| `lock_screen` | 锁定当前 Windows 会话 | 无 |
| `open_url` | 用默认浏览器打开网址 | 仅 `http://` / `https://`，长度 ≤ 500 |
| `open_app` | 用系统关联方式打开程序或文件 | 必须已存在的本地路径 |
| `run_script` | 运行本地脚本 | 必须存在且扩展名为 `.bat` / `.cmd` / `.ps1` |

## 默认状态

动作热键**默认全部关闭且未配置组合**；不会自动执行任何本机程序。
内置的全局热键动画（Ctrl+S 等）与动作热键相互独立，可单独启用。

## 安全说明

- 只执行用户通过设置气泡显式填写并校验通过的 URL / 本地路径；配置保存在 `settings.json` 的
  `action_targets` 中，**不会**从台词包/翻译包/网络下载内容里读取动作目标。
- `run_script` 接受 `.bat` / `.cmd`（`cmd /c`）或 `.ps1`（`powershell -NoProfile
  -ExecutionPolicy Bypass -File`），始终以参数列表启动、不经过 shell 字符串拼接；设置目标时
  会额外显示二次提示，请只填写你信任的脚本路径。
- `open_app` 等价于在资源管理器中双击该路径；不要填写来源不明的可执行文件。
- 动作热键在免打扰（DND）或非待机动画期间仍会被触发（它们是用户明确的全局快捷键），
  但 `pomo_toggle` 等动作内部仍遵守番茄钟原有状态机。
- `screenshot` 只发送按键事件，不读取/上传屏幕内容；`lock_screen` 调用系统锁定 API。

## 手动编辑 settings.json

```json
{
  "action_hotkey_on": true,
  "action_hotkey_map": {
    "pomo_toggle": {"mods": ["Ctrl", "Alt"], "key": "p"},
    "open_url": {"mods": ["Ctrl", "Alt"], "key": "u"}
  },
  "action_targets": {
    "open_url": "https://github.com/likanchen/clippy-pet-desktop"
  }
}
```

允许的 `mods`：`Ctrl`、`Alt`、`Shift`、`Win`；`key` 为单个字母/数字或 `F1`–`F24` 及
方向键/常用编辑键。无效组合或未知动作会在启动校验时被忽略。
