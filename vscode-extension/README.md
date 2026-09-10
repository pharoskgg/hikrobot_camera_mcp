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
