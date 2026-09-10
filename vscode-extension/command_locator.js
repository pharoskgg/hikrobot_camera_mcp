/**
 * 从 where.exe 的结果中选择 Windows 可以直接启动的客户端入口。
 * npm 同时生成无扩展名脚本和 .cmd 包装器，前者不能交给 Windows CreateProcess。
 */
function selectCommandPath(output, platform = process.platform) {
    const candidates = String(output)
        .split(/\r?\n/)
        .map((value) => value.trim())
        .filter(Boolean);
    if (platform !== "win32") return candidates[0];
    return candidates.find((value) => /\.cmd$/i.test(value))
        || candidates.find((value) => /\.exe$/i.test(value))
        || candidates.find((value) => /\.bat$/i.test(value))
        || candidates[0];
}

function quoteForCmd(value) {
    return `"${String(value).replace(/"/g, '""')}"`;
}

function windowsCommandLine(executable, args) {
    return [executable, ...args].map(quoteForCmd).join(" ");
}

function cmdCommandArgument(executable, args) {
    // cmd.exe /s /c 需要额外一层外引号，才能保留被引用的可执行文件路径。
    return `"${windowsCommandLine(executable, args)}"`;
}

module.exports = { selectCommandPath, windowsCommandLine, cmdCommandArgument };
