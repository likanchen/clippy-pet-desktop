# -*- coding: utf-8 -*-
"""Windows OTA 安装辅助脚本生成器（纯字符串拼装，无 Tk 依赖）。"""
import os


def write_update_helper(staged, target, *, stage_dir, app_version,
                        autostart_key, autostart_name_default,
                        old_pid=None, new_target=None,
                        autostart=False, cleanup=(),
                        autostart_name=None,
                        wait_poll=2, copy_retry=3,
                        launch_grace=8, launch_retry=8,
                        explorer_fallback=True):
    """写「等旧进程退出→放新 exe→重启（带兜底）」辅助脚本，返回其路径。
    target=正在运行的旧 exe；new_target=新 exe 路径（默认原地覆盖 target）。
    版本命名 exe 升级时 new_target 为新版本文件名：验证新进程存活后删除旧
    exe/cleanup 中的历史版本文件，并在 autostart 开启时把 Run 注册表项改指
    新路径。失败路径写 marker、清锁，绝不启动旧内容。mbcs 编码兼容中文路径。"""
    os.makedirs(stage_dir, exist_ok=True)
    helper = os.path.join(stage_dir, "install_update.cmd")
    fail_marker = os.path.join(stage_dir, "update_failed.txt")
    log_path = os.path.join(stage_dir, "install.log")
    old_base = os.path.basename(target)
    new_target = new_target or target
    new_base = os.path.basename(new_target)
    lock = os.path.join(stage_dir, "install.lock")
    wait_block = []
    if old_pid:
        wait_block = [
            "set /a n=0",
            ":wait",
            "set cnt=0",
            # 等「所有同名 exe 进程」退出：onefile 的 bootloader 父进程与子
            # 进程同名，只等 old_pid 会漏父进程（真机曾因此弹 Python DLL 错）
            'for /f %%a in (\'tasklist /NH /FI "IMAGENAME eq '
            + old_base
            + '" 2^>nul ^| find /c /v ""\') do set cnt=%%a',
            'if "%cnt%"=="0" goto wait_done',
            "ping -n %d 127.0.0.1 >nul" % max(1, int(wait_poll)),
            "set /a n+=1",
            "if %n% lss 15 goto wait",
            ":wait_done",
        ]
    new_abs = os.path.abspath(new_target)
    in_place = os.path.normcase(new_abs) == os.path.normcase(
        os.path.abspath(target))
    bak_path = new_target + ".bak"
    backup_lines = []
    restore_on_fail = []
    if in_place:
        # 原地覆盖升级：先把旧 exe 备份为 .bak，新版本启动失败时回滚它
        backup_lines = ['if exist "%s" copy /y "%s" "%s" >nul'
                        % (new_target, new_target, bak_path)]
        restore_on_fail = [
            'if exist "%s" copy /y "%s" "%s" >nul' % (bak_path, bak_path, new_target),
            'if exist "%s" start "" "%s"' % (bak_path, new_target),
        ]
    else:
        # 版本命名升级：旧 exe 仍在，启动失败时回退启动旧版本
        restore_on_fail = ['if exist "%s" start "" "%s"' % (target, target)]
    copy_block = [
        "set /a c=0",
        ":copy",
        'copy /y "%s" "%s" >nul' % (staged, new_target),
        "if not errorlevel 1 goto copied",
        "set /a c+=1",
        "if %c% lss 4 goto copy_wait",
        # 覆盖失败（exe 仍被锁等）：写 marker、清锁、退出，绝不启动旧内容
        '>> "%s" echo copy FAILED' % log_path,
        *restore_on_fail,
        'echo %s > "%s"' % (app_version, fail_marker),
        'del /q "%s"' % lock,
        "exit /b",
        ":copy_wait",
        "ping -n %d 127.0.0.1 >nul" % max(1, int(copy_retry)),
        "goto copy",
        ":copied",
        'del /q "%s"' % staged,
        '>> "%s" echo copied OK' % log_path,
    ]
    ok_block = []
    if autostart and not in_place:
        ok_block.append(
            'reg add "HKCU\\%s" /v %s /t REG_SZ /d "\\"%s\\"" /f >nul 2>nul'
            % (autostart_key, autostart_name or autostart_name_default, new_target))
    stale = []
    seen = set()
    for p in [target] + list(cleanup):
        ap = os.path.abspath(p)
        key = os.path.normcase(ap)
        if key == os.path.normcase(new_abs) or key in seen:
            continue
        seen.add(key)
        stale.append(ap)
    for p in stale:
        ok_block.append('del /q "%s" >nul 2>nul' % p)
    if in_place:
        ok_block.append('del /q "%s" >nul 2>nul' % bak_path)
    ok_block.append('>> "%s" echo new process started OK' % log_path)
    with open(helper, "w", encoding="mbcs", errors="replace") as f:
        f.write("\r\n".join([
            "@echo off",
            # PyInstaller onefile 父进程给子进程注入这些环境变量；helper/新 exe
            # 若继承它们，会被新 bootloader 当作「旧 _MEI 的子进程」而不解包，
            # 直接加载已被清理的旧 _MEI 目录 → Failed to load Python DLL。
            'set "_PYI_APPLICATION_HOME_DIR="',
            'set "_PYI_PARENT_PROCESS_LEVEL="',
            'set "_PYI_ARCHIVE_FILE="',
            'set "_PYI_SPLASH_IPC="',
            'set "_MEIPASS="',
            'set "_MEIPASS2="',
            'if exist "%s" exit /b' % lock,
            'echo %%RANDOM%% > "%s"' % lock,
            '> "%s" echo helper start ver=%s' % (log_path, app_version),
            *wait_block,
            *backup_lines,
            *copy_block,
            'start "" "%s"' % new_target,
            "ping -n %d 127.0.0.1 >nul" % max(1, int(launch_grace)),
            'tasklist /FI "IMAGENAME eq %s" 2>nul | find "%s" >nul'
            % (new_base, new_base),
            "if not errorlevel 1 goto ok",
            *( ['explorer.exe "%s"' % new_target] if explorer_fallback else [] ),
            "ping -n %d 127.0.0.1 >nul" % max(1, int(launch_retry)),
            'tasklist /FI "IMAGENAME eq %s" 2>nul | find "%s" >nul'
            % (new_base, new_base),
            "if not errorlevel 1 goto ok",
            '>> "%s" echo start failed, restoring old version' % log_path,
            *restore_on_fail,
            'echo %s > "%s"' % (app_version, fail_marker),
            'del /q "%s"' % lock,
            "exit /b",
            ":ok",
            *ok_block,
            'del /q "%s"' % lock,
            "exit /b",
        ]) + "\r\n")
    return helper


def write_dir_update_helper(staged_dir, app_dir, old_exe, new_exe, *,
                            stage_dir, app_version, autostart_key,
                            autostart_name_default, old_pid=None,
                            autostart=False, autostart_name=None,
                            wait_poll=2, launch_grace=8, launch_retry=8,
                            explorer_fallback=True):
    """写 onedir 就地更新辅助脚本：等旧进程退出 → 备份旧 exe/_internal →
    robocopy 新目录 → 启动新 exe 校验 → 成功清理旧版，失败回滚旧版并写 marker。
    staged_dir 为解压后的新版本目录（含新 exe 与 _internal）。"""
    os.makedirs(stage_dir, exist_ok=True)
    helper = os.path.join(stage_dir, "install_update_dir.cmd")
    fail_marker = os.path.join(stage_dir, "update_failed.txt")
    log_path = os.path.join(stage_dir, "install.log")
    lock = os.path.join(stage_dir, "install.lock")
    old_base = os.path.basename(old_exe)
    new_base = os.path.basename(new_exe)
    internal_dir = os.path.join(app_dir, "_internal")
    internal_bak = os.path.join(app_dir, "_internal.bak")
    old_bak = old_exe + ".bak"
    wait_block = []
    if old_pid:
        wait_block = [
            "set /a n=0",
            ":wait",
            "set cnt=0",
            'for /f %%a in (\'tasklist /NH /FI "IMAGENAME eq '
            + old_base + '" 2^>nul ^| find /c /v ""\') do set cnt=%%a',
            'if "%cnt%"=="0" goto wait_done',
            "ping -n %d 127.0.0.1 >nul" % max(1, int(wait_poll)),
            "set /a n+=1",
            "if %n% lss 15 goto wait",
            ":wait_done",
        ]
    explorer_lines = []
    if explorer_fallback:
        explorer_lines = [
            'explorer.exe "%s"' % new_exe,
            "ping -n %d 127.0.0.1 >nul" % max(1, int(launch_retry)),
            'tasklist /FI "IMAGENAME eq %s" 2>nul | find "%s" >nul'
            % (new_base, new_base),
            "if not errorlevel 1 goto ok",
        ]
    lines = [
        "@echo off",
        # 清理 PyInstaller 继承环境，避免新进程误认旧解包目录
        'set "_PYI_APPLICATION_HOME_DIR="',
        'set "_PYI_PARENT_PROCESS_LEVEL="',
        'set "_PYI_ARCHIVE_FILE="',
        'set "_PYI_SPLASH_IPC="',
        'set "_MEIPASS="',
        'set "_MEIPASS2="',
        'if exist "%s" exit /b' % lock,
        'echo %%RANDOM%% > "%s"' % lock,
        '> "%s" echo dir-helper start ver=%s' % (log_path, app_version),
        *wait_block,
        'if exist "%s" del /q "%s" >nul 2>nul' % (old_bak, old_bak),
        'if exist "%s" move /y "%s" "%s" >nul 2>nul'
        % (old_exe, old_exe, old_bak),
        'if exist "%s" rmdir /s /q "%s" >nul 2>nul' % (internal_bak, internal_bak),
        'if exist "%s" move /y "%s" "%s" >nul 2>nul'
        % (internal_dir, internal_dir, internal_bak),
        'robocopy "%s" "%s" /E /MOVE /NFL /NDL /NJH /NJS /NP /R:3 /W:2 >nul'
        % (staged_dir, app_dir),
        "if errorlevel 8 goto fail_copy",
        'start "" "%s"' % new_exe,
        "ping -n %d 127.0.0.1 >nul" % max(1, int(launch_grace)),
        'tasklist /FI "IMAGENAME eq %s" 2>nul | find "%s" >nul'
        % (new_base, new_base),
        "if not errorlevel 1 goto ok",
        *explorer_lines,
        '>> "%s" echo new process not found, restoring old version' % log_path,
        "goto fail",
        ":ok",
    ]
    if autostart:
        lines.append(
            'reg add "HKCU\\%s" /v %s /t REG_SZ /d "\\"%s\\"" /f >nul 2>nul'
            % (autostart_key, autostart_name or autostart_name_default,
               new_exe))
    lines += [
        'if exist "%s" del /q "%s" >nul 2>nul' % (old_bak, old_bak),
        'if exist "%s" rmdir /s /q "%s" >nul 2>nul' % (internal_bak, internal_bak),
    ]
    if os.path.normcase(os.path.abspath(old_exe)) != os.path.normcase(
            os.path.abspath(new_exe)):
        lines.append('if exist "%s" del /q "%s" >nul 2>nul' % (old_exe, old_exe))
    lines += [
        'if exist "%s" rmdir /s /q "%s" >nul 2>nul' % (staged_dir, staged_dir),
        '>> "%s" echo new process started OK' % log_path,
        'del /q "%s"' % lock,
        "exit /b",
        ":fail_copy",
        '>> "%s" echo copy FAILED' % log_path,
        ":fail",
        'if exist "%s" rmdir /s /q "%s" >nul 2>nul' % (internal_dir, internal_dir),
    ]
    if os.path.normcase(os.path.abspath(old_exe)) != os.path.normcase(
            os.path.abspath(new_exe)):
        lines.append('if exist "%s" del /q "%s" >nul 2>nul' % (new_exe, new_exe))
    else:
        lines.append('if exist "%s" del /q "%s" >nul 2>nul' % (new_exe, new_exe))
    lines += [
        'if exist "%s" move /y "%s" "%s" >nul 2>nul'
        % (internal_bak, internal_bak, internal_dir),
        'if exist "%s" move /y "%s" "%s" >nul 2>nul'
        % (old_bak, old_bak, old_exe),
        'start "" "%s"' % old_exe,
        'echo %s > "%s"' % (app_version, fail_marker),
        'del /q "%s"' % lock,
        "exit /b",
    ]
    with open(helper, "w", encoding="mbcs", errors="replace") as f:
        f.write("\r\n".join(lines) + "\r\n")
    return helper
