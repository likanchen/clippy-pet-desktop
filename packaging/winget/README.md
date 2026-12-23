# winget 分发

`packaging/winget/manifests/l/likanchen/ClippyPet/<version>/` 下的三份 YAML 由
`python make_winget_manifest.py` 生成（读取 `dist/ClippyPet-v<version>-setup.exe` 的真实
SHA256），并已用本地 `winget validate --manifest <dir>` 校验。

## 上架步骤（提交到 microsoft/winget-pkgs）

winget 的社区仓库需要从**你自己的 GitHub fork** 提交 PR；本仓库的自动化不会也不应
擅自代你提交。流程：

1. 确认对应版本的 GitHub Release 已上传 `ClippyPet-v<version>-setup.exe`（且 URL 可公开下载）。
2. Fork [microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs)。
3. 将 `packaging/winget/manifests/l/likanchen/ClippyPet/<version>/` 三份文件复制到
   fork 的相同路径：`manifests/l/likanchen/ClippyPet/<version>/`。
4. 在 fork 中提交并向上游 `microsoft/winget-pkgs` 发起 Pull Request。
   - 也可以安装 `wingetcreate` 后执行
     `wingetcreate submit --token <GitHubToken> packaging/winget/manifests/l/likanchen/ClippyPet/<version>`
     （该命令会创建 fork/分支并提交 PR）。
5. 等待 winget 机器人校验与人工审核。

## 版本更新

每次发布新版本后：

```bash
python make_installer.py --require
python make_winget_manifest.py
```

会生成新版本目录（旧版本清单保留在仓库中即可，winget 按版本目录索引）。
校验命令：

```bash
winget validate --manifest packaging\winget\manifests\l\likanchen\ClippyPet\<version>
```

注意：本地 `winget validate` 只校验清单结构与安装器哈希；上架审核还可能要求
Publisher/许可证信息与项目一致。当前清单使用 `Publisher: likanchen`、
`License: Proprietary`（项目未附 LICENSE 文件）；若之后添加开源许可证，请同步修改
`make_winget_manifest.py` 中的 `License` 字段。
