const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const YAML = require('yaml');

const ENTRY_ID = 'camera-mcp';
const CLIENT = '@deepseek-ai/dsh-mcp-client';

async function readManifest(profile) {
    const manifest = JSON.parse((await fs.readFile(path.join(profile, 'package.json'), 'utf8')).replace(/^\uFEFF/, ''));
    if (!Array.isArray(manifest.dsh?.profile?.bundles)) {
        throw new Error('不是有效的 DeepSeek Harness profile，未修改配置。');
    }
    return manifest;
}

async function discoverProfile({ configuredPath = '', env = process.env, home = os.homedir() } = {}) {
    // 桌面版 CLI 禁止操作 desktop；直接定位已有 profile，不依赖 CLI 或 PATH。
    const profile = configuredPath.trim() || path.join(env.DSH_HOME || path.join(home, '.dsh'), 'profiles', 'desktop');
    if (!path.isAbsolute(profile)) throw new Error('DeepSeek Harness 配置目录必须是绝对路径。');
    try {
        await readManifest(profile);
        return profile;
    } catch (error) {
        throw new Error(`无法使用 DeepSeek Harness 配置目录 ${profile}。请先安装并启动一次桌面版；自定义目录可设置 cameraMcp.deepseekHarnessProfilePath。原因：${error.message}`);
    }
}

function updatePatch(source, runtime, environment, hasBundle) {
    const doc = YAML.parseDocument(source.replace(/^\uFEFF/, ''), { uniqueKeys: true });
    if (doc.errors.length) throw new Error(`DeepSeek Harness 配置无法解析，未覆盖原文件：${doc.errors[0].message}`);
    if (doc.contents === null) doc.contents = doc.createNode([]);
    if (!YAML.isSeq(doc.contents)) throw new Error('DeepSeek Harness 配置必须是 YAML 列表，未覆盖原文件。');
    const matches = [];
    for (const item of doc.contents.items) {
        if (!YAML.isMap(item)) throw new Error('DeepSeek Harness 配置包含非对象条目。');
        if (item.get('id') === ENTRY_ID) matches.push(item);
        const inserted = item.get('insert');
        if (YAML.isSeq(inserted)) {
            for (const entry of inserted.items) {
                if (YAML.isMap(entry) && entry.get('id') === ENTRY_ID) matches.push(entry);
            }
        }
    }
    if (matches.length > 1) throw new Error('发现多个 camera-mcp 配置项，请先合并，未修改原文件。');
    let target = matches[0];
    if (target && target.get('name') && target.get('name') !== CLIENT) {
        throw new Error('camera-mcp 标识已被其他插件使用，未修改原文件。');
    }
    if (target && !target.get('name') && !hasBundle && !String(target.get('id', true).comment || '').includes('hikrobot-genicam-mcp')) {
        throw new Error('无法确认 camera-mcp 配置归属，未修改原文件。');
    }
    if (!target) {
        target = doc.createNode({ id: ENTRY_ID, name: CLIENT });
        if (hasBundle) doc.contents.add(target);
        else {
            const wrapper = doc.createNode({ insert: [] });
            wrapper.get('insert').add(target);
            doc.contents.add(wrapper);
        }
    }
    target.set('name', CLIENT);
    const idNode = target.get('id', true);
    if (!String(idNode.comment || '').includes('hikrobot-genicam-mcp')) {
        idNode.comment = [idNode.comment, ' 由 hikrobot-genicam-mcp 管理'].filter(Boolean).join('；');
    }
    target.set('disabled', false);
    let config = target.get('config');
    if (config && !YAML.isMap(config)) throw new Error('camera-mcp 的 config 不是对象，未修改原文件。');
    if (!config) { config = doc.createNode({}); target.set('config', config); }
    const managed = {
        serverName: 'camera', transport: 'stdio', command: runtime.executablePath,
        args: [], env: environment, cwd: environment.CAMERA_MCP_DATA_DIR || path.dirname(runtime.executablePath), toolCallTimeoutMs: 180000,
        startupTimeoutMs: 120000, failOnStartupError: true
    };
    for (const [key, value] of Object.entries(managed)) config.set(key, doc.createNode(value));
    return doc.toString({ lineWidth: 0 });
}

async function connectProfile(profile, runtime, environment) {
    const configPath = path.join(profile, 'cordis.patch.yml');
    const lockPath = `${configPath}.camera-mcp.lock`;
    let lock;
    try { lock = await fs.open(lockPath, 'wx'); }
    catch (error) {
        if (error.code === 'EEXIST') throw new Error(`DeepSeek Harness 接入正在进行。若上次异常退出，请确认没有接入任务后删除锁文件：${lockPath}`);
        throw error;
    }
    const temporary = `${configPath}.${crypto.randomUUID()}.tmp`;
    try {
        const manifest = await readManifest(profile);
        let original;
        try {
            if ((await fs.stat(configPath)).size > 2 * 1024 * 1024) throw new Error('配置文件过大，未修改。');
            original = await fs.readFile(configPath, 'utf8');
        } catch (error) { if (error.code !== 'ENOENT') throw error; }
        const updated = updatePatch(original || '', runtime, environment, manifest.dsh.profile.bundles.includes('@local/camera-mcp'));
        if (updated === original) return { changed: false, configPath };
        let backupPath;
        if (original !== undefined) {
            backupPath = `${configPath}.camera-mcp-${Date.now()}-${crypto.randomUUID()}.bak`;
            await fs.writeFile(backupPath, original, { flag: 'wx' });
        }
        await fs.writeFile(temporary, updated, { flag: 'wx' });
        // 避免检查期间桌面程序保存设置时覆盖其新内容。
        let latest;
        try { latest = await fs.readFile(configPath, 'utf8'); }
        catch (error) { if (error.code !== 'ENOENT') throw error; }
        if (latest !== original) throw new Error('DeepSeek Harness 配置刚被其他程序修改，请再次点击接入。');
        await fs.rename(temporary, configPath);
        return { changed: true, configPath, backupPath };
    } finally {
        await fs.rm(temporary, { force: true });
        await lock.close();
        await fs.unlink(lockPath);
    }
}

module.exports = { discoverProfile, connectProfile, updatePatch };
