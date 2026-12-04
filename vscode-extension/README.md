# 海康 GenICam MCP

该扩展内置独立的 Windows x64 MCP 运行程序，不需要用户安装 Python 或执行 `pip install`。

## 使用方法

1. 安装海康 MVS 及相机、采集卡对应的驱动。
2. 安装本 VSIX 并重新加载 VS Code。
3. VS Code 会自动注册“海康 GenICam MCP”。
4. 如需在 Codex 或 Claude Code 中使用，在命令面板执行“海康相机 MCP：接入 Codex”或“海康相机 MCP：接入 Claude Code”。

启动时的提示关闭后，可随时在命令面板执行“海康相机 MCP：打开配置向导”重新唤出一键配置菜单。

扩展会把 MCP 程序部署到 VS Code 的用户数据目录。图片和诊断文件也保存在该目录中，可通过“海康相机 MCP：打开数据目录”查看。

## 环境检查

在命令面板执行“海康相机 MCP：检查运行环境”，可以检查 MCP 程序、MVS 运行库、Codex CLI 和 Claude Code CLI。

当前发布包仅支持 Windows x64。MVS 和硬件驱动是系统级依赖，需要由用户或设备管理员安装。
扩展不包含厂商 DLL。通常无需填写路径；如果 MVS 安装在自定义位置，可在设置中填写
`cameraMcp.mvsDllPath`，值为 `MvCameraControl.dll` 的绝对路径。

## 更新记录

### 0.1.1

- 修复 npm 同时提供无扩展名脚本和 `.cmd` 时，Claude Code、Codex 接入可能出现 `spawn ENOENT` 的问题。
## DeepSeek Harness 一键接入

安装完整 Windows x64 VSIX 后，点击首次提示中的 **接入 DeepSeek Harness** 即可。也可以从命令面板执行 **海康相机 MCP：接入 DeepSeek Harness**，或从配置向导选择同名选项。

接入后重启 DeepSeek Harness 并新建会话，即可使用 `mcp__camera__*` 工具。无需安装 Python、Node.js，也无需把 `dsh`（有时被误写成 `dhs`）加入 PATH。MVS 和设备驱动仍需安装。

扩展直接更新桌面版已有的 `cordis.patch.yml`，默认位置为 `%USERPROFILE%\.dsh\profiles\desktop`；设置了 `DSH_HOME` 时使用其下的 `profiles\desktop`。首次使用请先启动一次 DeepSeek Harness，让其创建 profile。便携版、自定义 profile 或 VS Code 尚未继承新环境变量时，在 `cameraMcp.deepseekHarnessProfilePath` 中设置 profile 的绝对目录。

每次修改前会在配置旁生成 `.camera-mcp-时间戳-随机标识.bak` 备份，保留其他插件、配置及注释。重复接入不重复添加；已使用仓库 `@local/camera-mcp` bundle 的用户会获得同名覆盖项，切换到内置 EXE。扩展升级或修改 MVS 路径后，会刷新已经接入的客户端配置。配置损坏、标识冲突或并发写入时会报错，不会用空配置覆盖。

接入不修改账号凭据，也不自动重启 DeepSeek Harness。恢复时先关闭客户端，再用备份替换 `cordis.patch.yml`；若仍安装着本扩展，下次启动 VS Code 会刷新已记住的接入配置。移除时需同时停用本扩展，并删除配置中的 `camera-mcp` 项或恢复备份。

当前验证目标为 Windows x64 的 DeepSeek Harness 桌面版，使用 `@deepseek-ai/dsh-mcp-client` 和 Cordis patch 配置机制。未来若宿主改变配置机制，需要重新适配。扩展在本机运行，不能自动接入远端 SSH/WSL 内的独立 Harness。

若日志出现 `Could not create temporary directory`，可用 `cameraMcp.deepseekHarnessTempPath` 指定允许 EXE 解包的目录。本次验证环境的 C 盘用户目录出现该错误，原因尚未确定；在 E 盘隔离目录中已完成 Harness 客户端枚举和 EXE 只读调用验证。不能据此承诺所有机器的默认临时目录都能运行。
