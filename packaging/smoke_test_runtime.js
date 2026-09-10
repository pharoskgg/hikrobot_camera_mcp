// 对最终运行包执行完整的 MCP 初始化与工具枚举，避免只验证进程能启动。
const childProcess = require("child_process");
const path = require("path");

const executablePath = path.resolve(process.argv[2] || "dist/camera-mcp/camera-mcp.exe");
const processHandle = childProcess.spawn(executablePath, [], { stdio: ["pipe", "pipe", "pipe"] });
let stdoutBuffer = "";
let stderrBuffer = "";
let initialized = false;

const timeout = setTimeout(() => {
    processHandle.kill();
    console.error(`MCP 运行包握手超时。\n${stderrBuffer}`);
    process.exit(1);
}, 10000);

processHandle.on("error", (error) => {
    clearTimeout(timeout);
    console.error(`无法启动 MCP 运行包：${error.message}`);
    process.exit(1);
});

processHandle.stderr.on("data", (data) => {
    stderrBuffer += data.toString("utf8");
});

function send(message) {
    processHandle.stdin.write(`${JSON.stringify(message)}\n`);
}

processHandle.stdout.on("data", (data) => {
    stdoutBuffer += data.toString("utf8");
    let newlineIndex;
    while ((newlineIndex = stdoutBuffer.indexOf("\n")) >= 0) {
        const line = stdoutBuffer.slice(0, newlineIndex).trim();
        stdoutBuffer = stdoutBuffer.slice(newlineIndex + 1);
        if (!line) continue;

        let message;
        try {
            message = JSON.parse(line);
        } catch (error) {
            clearTimeout(timeout);
            processHandle.kill();
            console.error(`MCP 输出了无效 JSON：${line}`);
            process.exit(1);
        }

        if (message.id === 1 && !initialized) {
            initialized = true;
            send({ jsonrpc: "2.0", method: "notifications/initialized" });
            send({ jsonrpc: "2.0", id: 2, method: "tools/list", params: {} });
        }
        if (message.id === 2) {
            clearTimeout(timeout);
            const tools = message.result && Array.isArray(message.result.tools) ? message.result.tools : [];
            processHandle.kill();
            if (tools.length === 0) {
                console.error("MCP 运行包没有返回任何工具。 ");
                process.exit(1);
            }
            console.log(`MCP 初始化和工具枚举成功，工具数量：${tools.length}`);
            process.exit(0);
        }
    }
});

send({
    jsonrpc: "2.0",
    id: 1,
    method: "initialize",
    params: {
        protocolVersion: "2025-03-26",
        capabilities: {},
        clientInfo: { name: "camera-mcp-release-smoke", version: "1.0" }
    }
});
