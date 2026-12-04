const vscode = require("vscode");
const childProcess = require("child_process");
const fs = require("fs");
const path = require("path");
const util = require("util");
const { selectCommandPath, windowsCommandLine, cmdCommandArgument } = require("./command_locator");
const { discoverProfile, connectProfile } = require("./deepseek_harness");

const execFile = util.promisify(childProcess.execFile);
const PROVIDER_ID = "hikrobotGenicamMcp.provider";
const SERVER_NAME = "hikrobot-genicam";
const CONNECTIONS_KEY = "cameraMcp.connectedClients";

/** @type {vscode.OutputChannel} */
let outputChannel;

function platformRuntimeRelativePath() {
    if (process.platform !== "win32" || process.arch !== "x64") {
        throw new Error("当前版本仅支持 Windows x64。请在连接相机的 Windows x64 电脑上使用。 ");
    }
    return path.join("runtime", "windows-x64", "camera-mcp.exe");
}

async function deployRuntime(context) {
    const sourcePath = context.asAbsolutePath(platformRuntimeRelativePath());
    if (!fs.existsSync(sourcePath)) {
        throw new Error("扩展包中缺少 camera-mcp.exe，请使用完整发布版 VSIX。 ");
    }

    const version = context.extension.packageJSON.version;
    const runtimeDirectory = path.join(context.globalStorageUri.fsPath, "runtime", version);
    const executablePath = path.join(runtimeDirectory, "camera-mcp.exe");
    const dataDirectory = path.join(context.globalStorageUri.fsPath, "data");
    await fs.promises.mkdir(runtimeDirectory, { recursive: true });
    await fs.promises.mkdir(dataDirectory, { recursive: true });

    const sourceStat = await fs.promises.stat(sourcePath);
    const shouldCopy = !fs.existsSync(executablePath)
        || (await fs.promises.stat(executablePath)).size !== sourceStat.size;
    if (shouldCopy) {
        await fs.promises.copyFile(sourcePath, executablePath);
    }
    return { executablePath, dataDirectory, runtimeDirectory };
}

function runtimeEnvironment(runtime) {
    const environment = { CAMERA_MCP_DATA_DIR: runtime.dataDirectory };
    const configuredDllPath = vscode.workspace
        .getConfiguration("cameraMcp")
        .get("mvsDllPath", "")
        .trim();
    if (configuredDllPath) {
        environment.CAMERA_MCP_MVS_DLL = configuredDllPath;
    }
    return environment;
}

function environmentArguments(environment) {
    return Object.entries(environment).flatMap(([name, value]) => ["--env", `${name}=${value}`]);
}

async function findCommand(commandName) {
    try {
        const result = await execFile("where.exe", [commandName], {
            windowsHide: true,
            encoding: "utf8"
        });
        return selectCommandPath(result.stdout);
    } catch {
        return undefined;
    }
}

async function runCommand(executable, args, ignoreFailure = false) {
    outputChannel.appendLine(`> ${windowsCommandLine(executable, args)}`);
    try {
        let result;
        if (/\.(cmd|bat)$/i.test(executable)) {
            const commandLine = cmdCommandArgument(executable, args);
            result = await execFile(process.env.ComSpec || "cmd.exe", ["/d", "/s", "/c", commandLine], {
                windowsHide: true,
                windowsVerbatimArguments: true,
                encoding: "utf8"
            });
        } else {
            result = await execFile(executable, args, { windowsHide: true, encoding: "utf8" });
        }
        if (result.stdout) outputChannel.appendLine(result.stdout.trim());
        if (result.stderr) outputChannel.appendLine(result.stderr.trim());
        return result;
    } catch (error) {
        const stdout = error.stdout ? String(error.stdout).trim() : "";
        const stderr = error.stderr ? String(error.stderr).trim() : "";
        if (stdout) outputChannel.appendLine(stdout);
        if (stderr) outputChannel.appendLine(stderr);
        if (!ignoreFailure) throw error;
        return undefined;
    }
}

async function registerCodex(context, runtime, silent = false) {
    const codex = await findCommand("codex");
    if (!codex) throw new Error("没有找到 Codex CLI。请先安装 Codex，或确认 codex 命令已加入 PATH。 ");

    await runCommand(codex, ["mcp", "remove", SERVER_NAME], true);
    const environment = runtimeEnvironment(runtime);
    await runCommand(codex, [
        "mcp", "add", SERVER_NAME,
        ...environmentArguments(environment),
        "--", runtime.executablePath
    ]);
    await rememberConnection(context, "codex");
    if (!silent) vscode.window.showInformationMessage("海康相机 MCP 已接入 Codex，请重启 Codex 会话后使用。 ");
}

async function registerClaudeCode(context, runtime, silent = false) {
    const claude = await findCommand("claude");
    if (!claude) throw new Error("没有找到 Claude Code CLI。请先安装 Claude Code，或确认 claude 命令已加入 PATH。 ");

    await runCommand(claude, ["mcp", "remove", "--scope", "user", SERVER_NAME], true);
    const environment = runtimeEnvironment(runtime);
    const claudeEnvironment = Object.entries(environment).map(([name, value]) => `${name}=${value}`);
    await runCommand(claude, [
        "mcp", "add", "--transport", "stdio",
        "--env", ...claudeEnvironment,
        "--scope", "user", SERVER_NAME,
        "--", runtime.executablePath
    ]);
    await rememberConnection(context, "claudeCode");
    if (!silent) vscode.window.showInformationMessage("海康相机 MCP 已接入 Claude Code，请重启 Claude Code 会话后使用。 ");
}

async function rememberConnection(context, clientName) {
    const clients = new Set(context.globalState.get(CONNECTIONS_KEY, []));
    clients.add(clientName);
    await context.globalState.update(CONNECTIONS_KEY, [...clients]);
}

function deepseekProfileOptions() {
    return { configuredPath: vscode.workspace.getConfiguration("cameraMcp").get("deepseekHarnessProfilePath", "") };
}

async function registerDeepseekHarness(context, runtime, silent = false) {
    const profile = await discoverProfile(deepseekProfileOptions());
    // Harness 会清理子进程环境；PyInstaller 单文件版需要可写临时目录。
    const configuredTemporary = vscode.workspace.getConfiguration("cameraMcp").get("deepseekHarnessTempPath", "").trim();
    if (configuredTemporary && !path.isAbsolute(configuredTemporary)) throw new Error("DeepSeek Harness 临时目录必须是绝对路径。");
    const temporaryDirectory = configuredTemporary || path.join(runtime.dataDirectory, "tmp");
    await fs.promises.mkdir(temporaryDirectory, { recursive: true });
    const environment = { ...runtimeEnvironment(runtime), TEMP: temporaryDirectory, TMP: temporaryDirectory };
    for (const key of ["SystemRoot", "WINDIR"]) {
        if (process.env[key]) environment[key] = process.env[key];
    }
    const result = await connectProfile(profile, runtime, environment);
    outputChannel.appendLine(`DeepSeek Harness 配置：${result.configPath}（${result.changed ? "已更新" : "已是最新"}）`);
    if (result.backupPath) outputChannel.appendLine(`原配置备份：${result.backupPath}`);
    await rememberConnection(context, "deepseekHarness");
    if (!silent) vscode.window.showInformationMessage("海康相机 MCP 已接入 DeepSeek Harness。请重启 DeepSeek Harness 并新建会话使用。无需安装 Python 或配置 CLI PATH。");
}

async function refreshRememberedConnections(context, runtime) {
    const clients = context.globalState.get(CONNECTIONS_KEY, []);
    for (const clientName of clients) {
        try {
            if (clientName === "codex") await registerCodex(context, runtime, true);
            if (clientName === "claudeCode") await registerClaudeCode(context, runtime, true);
            if (clientName === "deepseekHarness") await registerDeepseekHarness(context, runtime, true);
        } catch (error) {
            outputChannel.appendLine(`自动刷新 ${clientName} 接入失败：${error.message}`);
        }
    }
}

async function runWithProgress(title, operation) {
    try {
        await vscode.window.withProgress(
            { location: vscode.ProgressLocation.Notification, title, cancellable: false },
            operation
        );
    } catch (error) {
        outputChannel.appendLine(error.stack || String(error));
        outputChannel.show(true);
        vscode.window.showErrorMessage(`海康相机 MCP：${error.message}`);
    }
}

async function runDiagnostics(context, runtime) {
    const lines = [];
    lines.push(`系统：${process.platform} ${process.arch}`);
    lines.push(`MCP 程序：${fs.existsSync(runtime.executablePath) ? "正常" : "缺失"}`);
    lines.push(`程序路径：${runtime.executablePath}`);
    lines.push(`数据目录：${runtime.dataDirectory}`);

    const configuredDllPath = vscode.workspace
        .getConfiguration("cameraMcp")
        .get("mvsDllPath", "")
        .trim();
    const mvsCandidates = [
        "C:\\Program Files (x86)\\Common Files\\MVS\\Runtime\\Win64_x64\\MvCameraControl.dll",
        "C:\\Program Files\\Common Files\\MVS\\Runtime\\Win64_x64\\MvCameraControl.dll"
    ];
    const configuredDll = configuredDllPath && fs.existsSync(configuredDllPath) ? configuredDllPath : undefined;
    const mvsInDefaultPath = mvsCandidates.find((candidate) => fs.existsSync(candidate));
    const mvsInPath = await findCommand("MvCameraControl.dll");
    lines.push(`MVS 运行库：${configuredDll || mvsInPath || mvsInDefaultPath || "未找到"}`);
    if (configuredDllPath && !configuredDll) {
        lines.push(`配置的 DLL 路径无效：${configuredDllPath}`);
    }
    lines.push(`Codex CLI：${(await findCommand("codex")) || "未找到"}`);
    lines.push(`Claude Code CLI：${(await findCommand("claude")) || "未找到"}`);
    try {
        lines.push(`DeepSeek Harness 配置：${await discoverProfile(deepseekProfileOptions())}（无需 CLI）`);
    } catch (error) {
        lines.push(`DeepSeek Harness：${error.message}`);
    }

    outputChannel.clear();
    outputChannel.appendLine("海康 GenICam MCP 环境检查");
    outputChannel.appendLine("=".repeat(32));
    lines.forEach((line) => outputChannel.appendLine(line));
    outputChannel.show(true);

    if (!configuredDll && !mvsInPath && !mvsInDefaultPath) {
        vscode.window.showWarningMessage("未找到 MvCameraControl.dll，请先安装海康 MVS 和相应设备驱动。 ");
    } else {
        vscode.window.showInformationMessage("海康相机 MCP 基础运行环境检查通过。 ");
    }
}

async function offerInitialSetup(context, runtime) {
    const promptedVersion = context.globalState.get("cameraMcp.promptedVersion");
    const currentVersion = context.extension.packageJSON.version;
    if (promptedVersion === currentVersion) return;
    await context.globalState.update("cameraMcp.promptedVersion", currentVersion);

    const choice = await vscode.window.showInformationMessage(
        "海康相机 MCP 已就绪。可以直接在 VS Code 中使用，也可以接入其他客户端。 ",
        "接入 Codex",
        "接入 Claude Code",
        "接入 DeepSeek Harness",
        "检查环境"
    );
    if (choice === "接入 Codex") {
        await runWithProgress("正在接入 Codex…", () => registerCodex(context, runtime));
    } else if (choice === "接入 Claude Code") {
        await runWithProgress("正在接入 Claude Code…", () => registerClaudeCode(context, runtime));
    } else if (choice === "接入 DeepSeek Harness") {
        await runWithProgress("正在接入 DeepSeek Harness…", () => registerDeepseekHarness(context, runtime));
    } else if (choice === "检查环境") {
        await runDiagnostics(context, runtime);
    }
}

async function openSetupWizard(context, runtime) {
    const choice = await vscode.window.showQuickPick([
        { label: "接入 Codex", description: "写入 Codex 用户级 MCP 配置", action: "codex" },
        { label: "接入 Claude Code", description: "写入 Claude Code 用户级 MCP 配置", action: "claudeCode" },
        { label: "接入 DeepSeek Harness", description: "自动接入桌面版，无需 CLI 或 PATH", action: "deepseekHarness" },
        { label: "同时接入 Codex 和 Claude Code", description: "连续完成两个客户端的配置", action: "both" },
        { label: "检查运行环境", description: "检查 MVS、MCP 程序和客户端命令", action: "diagnostics" }
    ], {
        title: "海康相机 MCP 配置向导",
        placeHolder: "选择要执行的操作"
    });
    if (!choice) return;
    if (choice.action === "codex") {
        await runWithProgress("正在接入 Codex…", () => registerCodex(context, runtime));
    } else if (choice.action === "claudeCode") {
        await runWithProgress("正在接入 Claude Code…", () => registerClaudeCode(context, runtime));
    } else if (choice.action === "deepseekHarness") {
        await runWithProgress("正在接入 DeepSeek Harness…", () => registerDeepseekHarness(context, runtime));
    } else if (choice.action === "both") {
        await runWithProgress("正在接入 Codex 和 Claude Code…", async () => {
            await registerCodex(context, runtime);
            await registerClaudeCode(context, runtime);
        });
    } else if (choice.action === "diagnostics") {
        await runDiagnostics(context, runtime);
    }
}

async function activate(context) {
    outputChannel = vscode.window.createOutputChannel("海康相机 MCP");
    context.subscriptions.push(outputChannel);

    let runtime;
    try {
        runtime = await deployRuntime(context);
    } catch (error) {
        outputChannel.appendLine(error.stack || String(error));
        vscode.window.showErrorMessage(`海康相机 MCP 初始化失败：${error.message}`);
        return;
    }

    const changeEmitter = new vscode.EventEmitter();
    context.subscriptions.push(changeEmitter);
    context.subscriptions.push(vscode.lm.registerMcpServerDefinitionProvider(PROVIDER_ID, {
        onDidChangeMcpServerDefinitions: changeEmitter.event,
        provideMcpServerDefinitions: async () => [new vscode.McpStdioServerDefinition({
            label: "海康 GenICam MCP",
            command: runtime.executablePath,
            args: [],
            cwd: vscode.Uri.file(runtime.dataDirectory),
            env: runtimeEnvironment(runtime),
            version: context.extension.packageJSON.version
        })],
        resolveMcpServerDefinition: async (server) => server
    }));

    context.subscriptions.push(vscode.commands.registerCommand("cameraMcp.connectCodex", () =>
        runWithProgress("正在接入 Codex…", () => registerCodex(context, runtime))));
    context.subscriptions.push(vscode.commands.registerCommand("cameraMcp.connectClaudeCode", () =>
        runWithProgress("正在接入 Claude Code…", () => registerClaudeCode(context, runtime))));
    context.subscriptions.push(vscode.commands.registerCommand("cameraMcp.connectDeepseekHarness", () =>
        runWithProgress("正在接入 DeepSeek Harness…", () => registerDeepseekHarness(context, runtime))));
    context.subscriptions.push(vscode.commands.registerCommand("cameraMcp.openSetupWizard", () =>
        openSetupWizard(context, runtime)));
    context.subscriptions.push(vscode.commands.registerCommand("cameraMcp.runDiagnostics", () =>
        runDiagnostics(context, runtime)));
    context.subscriptions.push(vscode.commands.registerCommand("cameraMcp.openDataDirectory", () =>
        vscode.env.openExternal(vscode.Uri.file(runtime.dataDirectory))));
    context.subscriptions.push(vscode.workspace.onDidChangeConfiguration(async (event) => {
        if (!["cameraMcp.mvsDllPath", "cameraMcp.deepseekHarnessProfilePath", "cameraMcp.deepseekHarnessTempPath"].some((key) => event.affectsConfiguration(key))) return;
        changeEmitter.fire();
        await refreshRememberedConnections(context, runtime);
        vscode.window.showInformationMessage("相机 MCP 配置已更新，请重启已接入的客户端后使用。 ");
    }));

    await refreshRememberedConnections(context, runtime);
    void offerInitialSetup(context, runtime);
}

function deactivate() {}

module.exports = { activate, deactivate };
