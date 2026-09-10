// 验证 Windows 下优先选择 npm 生成的 .cmd 包装器。
const assert = require("assert");
const {
    selectCommandPath,
    windowsCommandLine,
    cmdCommandArgument
} = require("../vscode-extension/command_locator");

assert.strictEqual(
    selectCommandPath(
        "C:\\Users\\test\\AppData\\Roaming\\npm\\claude\r\n"
        + "C:\\Users\\test\\AppData\\Roaming\\npm\\claude.cmd\r\n",
        "win32"
    ),
    "C:\\Users\\test\\AppData\\Roaming\\npm\\claude.cmd"
);

assert.strictEqual(
    windowsCommandLine("C:\\Program Files\\client.cmd", ["mcp", "list"]),
    '"C:\\Program Files\\client.cmd" "mcp" "list"'
);

assert.strictEqual(
    cmdCommandArgument("C:\\Program Files\\client.cmd", ["mcp", "list"]),
    '""C:\\Program Files\\client.cmd" "mcp" "list""'
);

assert.strictEqual(
    selectCommandPath(
        "C:\\Users\\test\\AppData\\Roaming\\npm\\codex\r\n"
        + "C:\\Users\\test\\AppData\\Roaming\\npm\\codex.cmd\r\n"
        + "C:\\Tools\\codex.exe\r\n",
        "win32"
    ),
    "C:\\Users\\test\\AppData\\Roaming\\npm\\codex.cmd"
);

assert.strictEqual(
    selectCommandPath("C:\\MVS\\MvCameraControl.dll\r\n", "win32"),
    "C:\\MVS\\MvCameraControl.dll"
);

console.log("客户端命令路径选择测试通过");
