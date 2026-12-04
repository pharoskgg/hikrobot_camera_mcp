const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const YAML = require('../vscode-extension/node_modules/yaml');
const { discoverProfile, connectProfile, updatePatch } = require('../vscode-extension/deepseek_harness');
const runtime = { executablePath: 'C:\\用户 甲\\MCP & 相机\\camera-mcp.exe' };
const environment = { CAMERA_MCP_DATA_DIR: 'C:\\用户 甲\\照片', CAMERA_MCP_MVS_DLL: 'D:\\SDK\\MvCameraControl.dll' };

test('新增接入保留其他配置、注释及中文路径，重复更新不重复插入', () => {
    const original = '# 用户配置\n- id: other\n  config:\n    value: keep\n';
    const first = updatePatch(original, runtime, environment, false);
    assert.match(first, /# 用户配置/);
    const second = updatePatch(first, runtime, environment, false);
    assert.equal(first, second);
    const items = YAML.parse(second);
    assert.equal(items[0].config.value, 'keep');
    assert.equal(items[1].insert[0].config.command, runtime.executablePath);
    assert.deepEqual(items[1].insert[0].config.env, environment);
});

test('已有开发版 bundle 使用覆盖项，不重复插入，升级更新 EXE 并清除旧环境', () => {
    const result = updatePatch('', runtime, environment, true);
    assert.equal(YAML.parse(result)[0].id, 'camera-mcp');
    assert.equal(YAML.parse(result)[0].insert, undefined);
    const updated = YAML.parse(updatePatch(result, { executablePath: 'C:\\v2\\camera-mcp.exe' }, {}, true));
    assert.equal(updated[0].config.command, 'C:\\v2\\camera-mcp.exe');
    assert.deepEqual(updated[0].config.env, {});
    assert.deepEqual(updated[0].config.args, []);
});

test('拒绝损坏、多文档、非列表和同名异类配置', () => {
    for (const text of ['[broken', 'key: value', '[]\n---\n[]', '- id: camera-mcp\n  name: other']) {
        assert.throws(() => updatePatch(text, runtime, environment, false));
    }
});

test('无 PATH 时从 DSH_HOME 发现配置；备份、幂等和并发保护', async (t) => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), '相机接入 '));
    t.after(() => fs.rm(root, { recursive: true, force: true }));
    const profile = path.join(root, 'profiles', 'desktop');
    await fs.mkdir(profile, { recursive: true });
    await fs.writeFile(path.join(profile, 'package.json'), JSON.stringify({ dsh: { profile: { bundles: [] } } }));
    const config = path.join(profile, 'cordis.patch.yml');
    await fs.writeFile(config, '\uFEFF# 保留\r\n[]\r\n');
    assert.equal(await discoverProfile({ env: { DSH_HOME: root, PATH: '' }, home: 'unused' }), profile);
    const result = await connectProfile(profile, runtime, environment);
    assert.equal(await fs.readFile(result.backupPath, 'utf8'), '\uFEFF# 保留\r\n[]\r\n');
    assert.equal((await connectProfile(profile, runtime, environment)).changed, false);
    await fs.writeFile(`${config}.camera-mcp.lock`, '占用');
    await assert.rejects(connectProfile(profile, runtime, environment), /正在|锁/);
    await fs.unlink(`${config}.camera-mcp.lock`);
    await fs.writeFile(config, '[损坏');
    await assert.rejects(connectProfile(profile, runtime, environment));
    assert.equal(await fs.readFile(config, 'utf8'), '[损坏');
});

test('缺少有效桌面配置时给出引导，不创建假成功配置', async () => {
    await assert.rejects(discoverProfile({ env: {}, home: path.join(os.tmpdir(), 'missing-camera-profile') }), /启动|配置/);
});
