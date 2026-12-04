// 使用指定 Harness 安装包自带的配置合成器和 MCP 客户端，不安装 npm 版客户端。
// 调用方式：Electron 的 ELECTRON_RUN_AS_NODE=1 模式运行本文件，参数为安装目录和解包后的扩展目录。
const fs = require('node:fs');
const { spawn } = require('node:child_process');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const assert = require('node:assert/strict');

async function callStatus(command, env) {
    await new Promise((resolve, reject) => {
        const child = spawn(command, [], { env: { ...process.env, ...env }, windowsHide: true });
        let buffer = '';
        const timer = setTimeout(() => finish(new Error('只读工具调用超时')), 30000);
        let finished = false;
        function finish(error) {
            if (finished) return;
            finished = true;
            clearTimeout(timer);
            child.kill();
            child.once('close', () => error ? reject(error) : resolve());
        }
        const send = (data) => child.stdin.write(JSON.stringify({ jsonrpc: '2.0', ...data }) + '\n');
        child.on('error', finish);
        child.on('exit', (code) => { if (!finished) finish(new Error(`服务提前退出：${code}`)); });
        child.stderr.resume();
        child.stdout.on('data', (data) => {
            buffer += data.toString('utf8');
            while (buffer.includes('\n')) {
                const index = buffer.indexOf('\n');
                const line = buffer.slice(0, index); buffer = buffer.slice(index + 1);
                try {
                    const response = JSON.parse(line);
                    if (response.error) return finish(new Error(JSON.stringify(response.error)));
                    if (response.id === 1) {
                        send({ method: 'notifications/initialized' });
                        send({ id: 2, method: 'tools/call', params: { name: 'get_device_status', arguments: {} } });
                    } else if (response.id === 2) {
                        assert.equal(response.result.isError, false);
                        assert.ok(response.result.content.length > 0);
                        finish();
                    }
                } catch (error) { finish(error); }
            }
        });
        send({ id: 1, method: 'initialize', params: { protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: '相机验收', version: '1' } } });
    });
}

(async () => {
    const [install, extension] = process.argv.slice(2);
    const root = path.join(install, 'resources', 'app.asar', 'dsh', 'node_modules');
    const load = (name) => import(pathToFileURL(path.join(root, name, 'lib', 'index.js')).href);
    const { composeEntries } = await load('@deepseek-ai/dsh-app-boot');
    const client = await load('@deepseek-ai/dsh-mcp-client');
    const { Context } = await load('@deepseek-ai/cordis');
    const YAML = require(path.join(extension, 'node_modules', 'yaml'));
    const { connectProfile } = require(path.join(extension, 'deepseek_harness'));
    const temporary = fs.mkdtempSync(path.join(path.dirname(extension), '海康 Harness 验收 '));
    const context = new Context();
    try {
        process.env.PATH = process.env.SystemRoot + '\\System32';
        fs.writeFileSync(path.join(temporary, 'package.json'), JSON.stringify({ dsh: { profile: { bundles: [] } } }));
        const runtime = { executablePath: path.join(extension, 'runtime', 'windows-x64', 'camera-mcp.exe') };
        const env = { CAMERA_MCP_DATA_DIR: temporary, TEMP: temporary, TMP: temporary, SystemRoot: process.env.SystemRoot };
        const result = await connectProfile(temporary, runtime, env);
        assert.equal((await connectProfile(temporary, runtime, env)).changed, false);
        const entries = composeEntries([YAML.parse(fs.readFileSync(result.configPath, 'utf8'))]);
        assert.equal(entries.length, 1);
        const config = client.Config(entries[0].config);
        const probe = await client.probeServer(context, config, { timeoutMs: 30000 });
        assert.equal(probe.ok, true, JSON.stringify(probe));
        assert.ok(probe.toolNames.includes('get_device_status'));
        await callStatus(runtime.executablePath, env);
        console.log(`Harness 自带客户端验证通过：${probe.toolNames.length} 个工具；无 dsh PATH；干净 profile；重复接入无重复项。`);
        console.log('成品 EXE 的 get_device_status 只读工具实际调用通过。');
    } finally {
        if (context.stop) await context.stop();
        fs.rmSync(temporary, { recursive: true, force: true });
    }
})().catch((error) => { console.error(error); process.exitCode = 1; });
