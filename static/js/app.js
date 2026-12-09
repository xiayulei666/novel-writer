/**
 * 写小说 - 前端应用
 * 连接 Flask 后端 API
 */

// ==================== 全局状态 ====================
const state = {
    currentNovelId: null,
    currentChapterId: null,
    currentTab: 'outline',
    modelConnected: false,
    currentService: null,
    novels: {},      // { id: { ... } }
    projectList: [],  // 简单列表
    // 批量生成内容相关状态
    isGeneratingAll: false,      // 是否正在批量生成
    shouldStopGenAll: false,     // 是否请求停止
    currentGenAllChapterIndex: 0, // 当前正在生成的章节索引
    genAllChapterQueue: []        // 待生成的章节队列
};

// ==================== API 基础 ====================
const API_BASE = '';  // 同源

/**
 * HTML 转义。
 * 项目标题、章节标题、大纲正文都来自用户输入或模型输出，
 * 直接拼进 innerHTML 就是存储型 XSS，必须先转义。
 */
function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

async function api(method, path, body = null) {
    const opts = {
        method,
        headers: { 'Content-Type': 'application/json' }
    };
    if (body) opts.body = JSON.stringify(body);

    const resp = await fetch(API_BASE + path, opts);

    // 服务端出错时可能返回 HTML,直接 resp.json() 会抛看不懂的 SyntaxError
    const text = await resp.text();
    let json;
    try {
        json = text ? JSON.parse(text) : {};
    } catch (e) {
        throw new Error(`服务器返回了非 JSON 内容 (HTTP ${resp.status})`);
    }

    if (json.error) {
        const err = new Error(json.message || json.error);
        // 附加原始输出信息
        if (json.prompt) err.raw_prompt = json.prompt;
        if (json.raw_output) err.raw_output = json.raw_output;
        throw err;
    }
    if (!resp.ok) {
        throw new Error(json.message || `请求失败 (HTTP ${resp.status})`);
    }
    return json;
}

// ==================== 初始化 ====================
async function init() {
    try {
        // 加载项目列表
        await loadProjectList();
        
        // 尝试恢复上次选择的项目
        const lastProjectId = localStorage.getItem('currentNovelId');
        if (lastProjectId) {
            // 转换为数字比较，因为项目ID在API中是数字
            const lastId = String(lastProjectId);
            const found = state.projectList.find(p => String(p.id) === lastId);
            if (found) {
                await switchProject(found.id);
                return;
            }
        }
        // 如果没有上次选择，默认选第一个
        if (state.projectList.length > 0) {
            await switchProject(state.projectList[0].id);
        }
    } catch (e) {
        console.error('初始化失败:', e);
        toast('初始化失败: ' + e.message, 'error');
    }
}

// ==================== 项目管理 ====================
async function loadProjectList() {
    try {
        const resp = await api('GET', '/api/projects');
        state.projectList = resp.data || [];
        renderProjectSelect();
    } catch (e) {
        console.error('加载项目列表失败:', e);
    }
}

function renderProjectSelect() {
    // 渲染自定义下拉框
    const menu = document.getElementById('projectDropdownMenu');
    const currentName = document.getElementById('currentProjectName');

    if (!menu) return;

    menu.innerHTML = '';

    state.projectList.forEach(p => {
        const item = document.createElement('div');
        item.className = 'dropdown-item' + (p.id === state.currentNovelId ? ' selected' : '');

        const nameEl = document.createElement('span');
        nameEl.className = 'dropdown-item-name';
        nameEl.textContent = p.title || '未命名';
        nameEl.addEventListener('click', () => switchProject(p.id));

        const delEl = document.createElement('span');
        delEl.className = 'dropdown-item-delete';
        delEl.textContent = '×';
        delEl.addEventListener('click', (e) => {
            e.stopPropagation();
            confirmDeleteProject(p.id, p.title);
        });

        item.appendChild(nameEl);
        item.appendChild(delEl);
        menu.appendChild(item);
    });

    // 更新当前显示的项目名
    if (state.currentNovelId) {
        const current = state.projectList.find(p => p.id === state.currentNovelId);
        if (current) {
            currentName.textContent = current.title;
        }
    }
}

function toggleProjectDropdown() {
    const menu = document.getElementById('projectDropdownMenu');
    menu.classList.toggle('show');
}

// 点击其他地方关闭下拉框
document.addEventListener('click', function(e) {
    const dropdown = document.getElementById('projectDropdown');
    const menu = document.getElementById('projectDropdownMenu');
    if (dropdown && !dropdown.contains(e.target)) {
        menu.classList.remove('show');
    }
});

function confirmDeleteProject(id, title) {
    if (confirm(`确定要删除项目「${title}」吗？\n\n此操作不可恢复！`)) {
        deleteProject(id);
    }
}

async function deleteProject(id) {
    try {
        await api('DELETE', `/api/projects/${id}`);
        
        // 从列表中移除
        state.projectList = state.projectList.filter(p => p.id !== id);
        delete state.novels[id];
        
        // 如果删除的是当前项目，切换到第一个
        if (state.currentNovelId === id) {
            if (state.projectList.length > 0) {
                await switchProject(state.projectList[0].id);
            } else {
                state.currentNovelId = null;
                document.getElementById('currentProjectName').textContent = '— 选择项目 —';
            }
        }
        
        renderProjectSelect();
        toast('项目已删除', 'success');
    } catch (e) {
        toast('删除失败: ' + e.message, 'error');
    }
}

async function switchProject(id) {
    if (!id) return;
    // 生成中禁止切换项目
    if (_batchGenAllActive) {
        toast('批量生成中，请稍后切换项目', 'warning');
        return;
    }
    try {
        const resp = await api('GET', `/api/projects/${id}`);
        const project = resp.data;
        state.novels[id] = project;
        state.currentNovelId = id;
        
        // 保存到localStorage
        localStorage.setItem('currentNovelId', id);

        // 默认选中第一个章节（不自动切换视图）
        const chapters = Object.values(project.chapters || {});
        if (chapters.length > 0) {
            const sorted = chapters.sort((a, b) => a.order - b.order);
            state.currentChapterId = sorted[0].id;
        } else {
            state.currentChapterId = null;
        }

        // 更新 UI
        updateNovelCard(project);
        renderChapterList();
        renderProjectSelect();  // 更新下拉框

        // 关闭下拉框
        const menu = document.getElementById('projectDropdownMenu');
        if (menu) menu.classList.remove('show');

        // 默认显示小说设置页面，而不是第一个章节
        showNovelSettings();
    } catch (e) {
        toast('加载项目失败: ' + e.message, 'error');
    }
}

// 重新加载当前项目
async function loadNovel(novelId) {
    if (!novelId) return;
    try {
        const resp = await api('GET', `/api/projects/${novelId}`);
        const project = resp.data;
        state.novels[novelId] = project;
        state.currentNovelId = novelId;
        
        // 保存当前选中的章节
        const prevChapterId = state.currentChapterId;
        
        // 更新UI
        const chapters = Object.values(project.chapters || {});
        if (chapters.length > 0) {
            // 优先恢复之前选中的章节，否则选第一章
            const sorted = chapters.sort((a, b) => a.order - b.order);
            if (prevChapterId && project.chapters[prevChapterId]) {
                state.currentChapterId = prevChapterId;
            } else {
                state.currentChapterId = sorted[0].id;
            }
        }
        renderChapterList();
        updateBtnStates(state.novels[novelId]?.chapters?.[state.currentChapterId]);
        // 尝试加载世界状态
        loadWorldState();
    } catch (e) {
        console.error('加载项目失败:', e);
    }
}

// ==========================================
// 世界状态
// ==========================================
async function loadWorldState() {
    if (!state.currentNovelId) return;
    const panel = document.getElementById('worldStatePanel');
    const editor = document.getElementById('worldStateEditor');
    const status = document.getElementById('worldStateStatus');
    // 不自动填充编辑器，保持空白等待用户点"确认以上内容"
    editor.value = '';
    panel.style.display = 'block';
    status.textContent = '请在下方编辑区查看生成结果';
}

/** 从用户输入构建世界状态（用于初始化） */
function buildWorldStateFromUserInput() {
    const items = document.getElementById('nsItems').value || '';
    const ordinary_items = document.getElementById('nsOrdItems').value || '';
    return {
        characters: {},
        plot: { current_timeline: '', current_phase: '', major_events: [], suspense_queue: [], unresolved_mysteries: [] },
        items: {},
        ordinary_items: ordinary_items,
        environment: {
            current_scene: '', time: '', atmosphere: '',
            location: { place: '', faction: '' },
            politics: { regime_pressure: '', social_mood: '', key_policy: '' },
            world_vars: { male_female_ratio: '', gene_supremacy: '', tech_level: '', ethical_baseline: '' }
        }
    };
}

async function supplementOrdinaryItems() {
    // 大模型补充普通道具
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    const ordItems = document.getElementById('nsOrdItems').value.trim();
    if (!ordItems) { toast('请先输入普通道具', 'warning'); return; }
    toast('正在让模型补充普通道具...', '');
    try {
        const resp = await api('POST', `/api/projects/${state.currentNovelId}/world-state/supplement`, {
            items: document.getElementById('nsItems').value || '',
            ordinary_items: ordItems
        });
        // 用返回的 ordinary_items 字段更新普通道具输入框
        const ordResult = resp.data?.ordinary_items || ordItems;
        document.getElementById('nsOrdItems').value = ordResult;
        toast('普通道具已补充', 'success');
    } catch (e) {
        toast('补充失败: ' + e.message, 'error');
    }
}

async function confirmAndGenerateWorldState() {
    // 确认以上内容 → 生成世界状态并保存
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    toast('正在生成世界状态...', '');
    try {
        // 调用智能补充API
        const resp = await api('POST', `/api/projects/${state.currentNovelId}/world-state/supplement`, {
            items: document.getElementById('nsItems').value || '',
            ordinary_items: document.getElementById('nsOrdItems').value || ''
        });
        // 生成后自动保存到文件
        await api('PUT', `/api/projects/${state.currentNovelId}/world-state`, resp.data);
        // 更新编辑器显示
        const editor = document.getElementById('worldStateEditor');
        editor.value = JSON.stringify(resp.data, null, 2);
        document.getElementById('worldStateStatus').textContent = '世界状态已生成并保存 ✓';
        toast('世界状态已生成并保存', 'success');
    } catch (e) {
        toast('生成失败: ' + e.message, 'error');
    }
}

async function saveWorldState() {
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    const editor = document.getElementById('worldStateEditor');
    try {
        const data = JSON.parse(editor.value);
        await api('PUT', `/api/projects/${state.currentNovelId}/world-state`, data);
        document.getElementById('worldStateStatus').textContent = '已保存 ✓';
        toast('世界状态已保存', 'success');
    } catch (e) {
        if (e.message.includes('JSON')) {
            toast('JSON格式错误，请检查', 'error');
        } else {
            toast('保存失败: ' + e.message, 'error');
        }
    }
}

async function createProject() {
    const name = document.getElementById('newName').value.trim();
    if (!name) { toast('请输入项目名称', 'warning'); return; }

    try {
        const resp = await api('POST', '/api/projects', {
            title: name,
            totalWords: parseInt(document.getElementById('newWords').value) || 100000,
            perChapterWords: parseInt(document.getElementById('newPerChapter').value) || null,
            targetChapters: parseInt(document.getElementById('newChapters').value) || 5,
            world: document.getElementById('newDesc').value,
            style: document.getElementById('newStyle').value,
            plot: document.getElementById('newPlot').value,
            chars: document.getElementById('newChars').value,
            items: document.getElementById('newItems').value || '',
            ordinary_items: document.getElementById('newOrdItems').value || ''
        });

        hideModal('newProjectModal');
        await loadProjectList();
        await switchProject(resp.data.id);
        toast(`项目「${name}」已创建`, 'success');
        // 创建后自动生成世界状态（如果模型已连接）
        if (state.modelConnected) {
            setTimeout(() => generateWorldState(), 500);
        }
    } catch (e) {
        toast('创建失败: ' + e.message, 'error');
    }
}

// 导入项目
let pendingImportData = null;

function handleImportFileSelect() {
    const input = document.getElementById('importFileInput');
    const file = input.files?.[0];
    if (!file) return;
    
    // 检测文件类型
    if (file.name.endsWith('.zip')) {
        // zip文件：显示zip导入预览
        pendingImportData = null;
        const previewDiv = document.getElementById('importPreview');
        const previewContent = document.getElementById('importPreviewContent');
        const btnConfirm = document.getElementById('btnConfirmImport');
        
        previewContent.innerHTML = `<strong>${escapeHtml(file.name)}</strong><br>项目备份文件（ZIP）<br><span style="color:#22c55e;">✓ 将导入为新项目</span>`;
        previewDiv.style.display = 'block';
        btnConfirm.disabled = false;
        return;
    }
    
    // json文件：原有逻辑
    const reader = new FileReader();
    reader.onload = (e) => {
        try {
            const data = JSON.parse(e.target.result);
            pendingImportData = data;
            
            // 显示预览
            const previewDiv = document.getElementById('importPreview');
            const previewContent = document.getElementById('importPreviewContent');
            const btnConfirm = document.getElementById('btnConfirmImport');
            
            const title = data.title || '未命名';
            const chapterCount = Object.keys(data.chapters || {}).length;
            
            // 检查是否有 v1.0 格式需要迁移
            let needMigration = false;
            let sectionCount = 0;
            for (const ch of Object.values(data.chapters || {})) {
                if (!ch.sections) {
                    needMigration = true;
                } else {
                    sectionCount += Object.keys(ch.sections).length;
                }
            }
            
            let preview = `<strong>${escapeHtml(title)}</strong><br>`;
            preview += `章节数：${chapterCount}<br>`;
            if (needMigration) {
                preview += `<span style="color:#f59e0b;">⚠️ 检测到 v1.0 格式，将自动迁移到 v1.1</span><br>`;
            } else {
                preview += `节数：${sectionCount}`;
            }
            
            previewContent.innerHTML = preview;
            previewDiv.style.display = 'block';
            btnConfirm.disabled = false;
        } catch (err) {
            toast('JSON 解析失败', 'error');
            pendingImportData = null;
        }
    };
    reader.readAsText(file);
}

async function confirmImportProject() {
    const fileInput = document.getElementById('importFileInput');
    const file = fileInput.files?.[0];
    
    if (!file) {
        toast('请先选择文件', 'warning');
        return;
    }
    
    try {
        let resp;
        
        if (file.name.endsWith('.zip')) {
            // zip文件：使用FormData上传
            const formData = new FormData();
            formData.append('file', file);
            
            const response = await fetch('/api/projects/import', {
                method: 'POST',
                body: formData
            });
            
            if (!response.ok) {
                const err = await response.json();
                throw new Error(err.message || '导入失败');
            }
            resp = await response.json();
        } else {
            // json文件：使用原有API
            if (!pendingImportData) {
                toast('请先选择文件', 'warning');
                return;
            }
            resp = await api('POST', '/api/projects/import', {
                projectData: pendingImportData
            });
        }
        
        hideModal('importProjectModal');
        pendingImportData = null;
        document.getElementById('importFileInput').value = '';
        document.getElementById('importPreview').style.display = 'none';
        
        await loadProjectList();
        await switchProject(resp.data.id);
        toast(`项目「${resp.data.title}」已导入`, 'success');
    } catch (e) {
        toast('导入失败: ' + e.message, 'error');
    }
}

async function saveNovel() {
    // 保存当前章节
    await saveOutline();
    toast('项目已保存', 'success');
}

// ==================== 项目导出 ====================
async function exportCurrentProject() {
    const n = state.novels[state.currentNovelId];
    if (!n) {
        toast('请先选择一个项目', 'warning');
        return;
    }
    
    toast('正在导出...', 'info');
    
    // 调用导出API
    window.location.href = `/api/projects/${n.id}/export`;
    
    toast('导出成功', 'success');
}

// ==================== 小说信息 ====================
function updateNovelCard(n) {
    document.getElementById('novelTitleDisplay').textContent = n.title;
    const summary = [n.world, n.plot].filter(Boolean).join('。').substring(0, 80);
    document.getElementById('novelSummary').textContent = summary ? summary + '...' : '（暂无简介）';

    const chapters = Object.values(n.chapters || {});
    const done = chapters.filter(c => {
        const hasSectionsDone = c.sections && Object.values(c.sections).some(s => s.contentStatus === 'done' && s.content);
        return hasSectionsDone || c.contentStatus === 'done';
    }).length;
    document.getElementById('chapterCount').textContent = chapters.length + '章 · ' + done + '完成';

    const total = getTotalWordsDisplay();
    // projectSel is now a custom dropdown, no need to set value here
}

function getTotalWordsDisplay() {
    const n = state.novels[state.currentNovelId];
    if (!n) return null;
    if (n.perChapterWords && n.targetChapters) return n.perChapterWords * n.targetChapters;
    return n.totalWords;
}

function getPerChapterTarget() {
    const n = state.novels[state.currentNovelId];
    if (!n) return null;
    if (n.perChapterWords) return n.perChapterWords;
    if (n.totalWords && n.targetChapters) return Math.round(n.totalWords / n.targetChapters);
    return null;
}

// ==================== 章节列表 ====================
function renderChapterList() {
    const n = state.novels[state.currentNovelId];
    const list = document.getElementById('chapterList');
    if (!n || !n.chapters) {
        list.innerHTML = '<div class="empty-state"><div class="empty-state__icon">📝</div><p>暂无章节</p></div>';
        return;
    }

    list.innerHTML = '';
    Object.values(n.chapters).sort((a, b) => a.order - b.order).forEach(ch => {
        // 检查是否有节数据
        const hasSections = ch.sections && Object.keys(ch.sections).length > 0;
        const sectionCount = hasSections ? Object.keys(ch.sections).length : 0;
        const doneSections = hasSections ? Object.values(ch.sections).filter(s => s.contentStatus === 'done').length : 0;
        
        const div = document.createElement('div');
        div.className = 'chapter-item' + (ch.id === state.currentChapterId ? ' active' : '');
        div.dataset.id = ch.id;
        
        // 章节点击事件
        div.onclick = (e) => {
            // 如果点击的是展开/折叠按钮，不触发章节选择
            if (e.target.classList.contains('section-toggle')) return;
            selectChapter(ch.id);
        };
        div.oncontextmenu = e => showCtx(e, ch.id);

        const outlineLabel = { pending: '未确认', editing: '编辑中', confirmed: '已确认' }[ch.outlineStatus];
        const hasSectionsDone = ch.sections && Object.values(ch.sections).some(s => s.contentStatus === 'done' && s.content);
        const effectiveContentStatus = hasSectionsDone ? 'done' : ch.contentStatus;
        const contentLabel = { empty: '空白', generating: '生成中', done: '已完成', pending: '待生成' }[effectiveContentStatus] || '待生成';
        
        // 节展开/折叠按钮
        const sectionToggle = document.createElement('button');
        sectionToggle.className = 'section-toggle';
        sectionToggle.textContent = hasSections
            ? `${doneSections}/${sectionCount}节 ▾`
            : '添加节';
        sectionToggle.addEventListener('click', (e) => toggleChapterSections(e, ch.id));

        const actionsEl = document.createElement('div');
        actionsEl.className = 'chapter-item__actions';
        actionsEl.appendChild(sectionToggle);

        const headerEl = document.createElement('div');
        headerEl.className = 'chapter-item__header';

        const titleEl = document.createElement('div');
        titleEl.className = 'chapter-item__title';
        titleEl.textContent = `📖 ${ch.title || ''}`;
        headerEl.appendChild(titleEl);
        headerEl.appendChild(actionsEl);

        const synopsisEl = document.createElement('div');
        synopsisEl.className = 'chapter-item__synopsis';
        synopsisEl.textContent = (ch.outline || ch.synopsis || '').substring(0, 40);

        const statusEl = document.createElement('div');
        statusEl.className = 'chapter-item__status';

        const outlineTag = document.createElement('span');
        outlineTag.className = `status-tag status-tag--${ch.outlineStatus || 'pending'}`;
        outlineTag.textContent = outlineLabel || '';

        const contentTag = document.createElement('span');
        contentTag.className = `status-tag status-tag--${effectiveContentStatus === 'done' ? 'done' : 'empty'}`;
        contentTag.textContent = contentLabel;

        statusEl.appendChild(outlineTag);
        statusEl.appendChild(contentTag);

        const sectionsEl = document.createElement('div');
        sectionsEl.className = 'chapter-sections';
        sectionsEl.id = `sections-${ch.id}`;
        sectionsEl.style.display = 'none';

        div.appendChild(headerEl);
        div.appendChild(synopsisEl);
        div.appendChild(statusEl);
        div.appendChild(sectionsEl);
        list.appendChild(div);
    });
}

// 展开/折叠章节的节列表
async function toggleChapterSections(event, chapterId) {
    event.stopPropagation();
    const sectionContainer = document.getElementById(`sections-${chapterId}`);
    if (!sectionContainer) return;
    
    if (sectionContainer.style.display === 'none') {
        // 展开
        sectionContainer.style.display = 'block';
        await renderChapterSections(chapterId);
    } else {
        // 折叠
        sectionContainer.style.display = 'none';
    }
}

// 渲染章节下的节列表
async function renderChapterSections(chapterId) {
    const n = state.novels[state.currentNovelId];
    const ch = n?.chapters?.[chapterId];
    const container = document.getElementById(`sections-${chapterId}`);
    console.log('renderChapterSections:', chapterId, 'ch?', !!ch, 'container?', !!container, 'sections?', ch?.sections);
    if (!ch || !container) return;
    
    // 如果还没有节数据，先获取
    if (!ch.sections || Object.keys(ch.sections).length === 0) {
        try {
            const resp = await api('GET', `/api/projects/${state.currentNovelId}/chapters/${chapterId}/sections`);
            ch.sections = {};
            resp.data.forEach(s => {
                ch.sections[s.id] = s;
            });
        } catch (e) {
            console.error('获取节列表失败:', e);
        }
    }
    
    if (!ch.sections || Object.keys(ch.sections).length === 0) {
        container.innerHTML = '<div class="sections-empty">暂无节，点击"添加节"创建</div>';
        return;
    }
    
    container.innerHTML = '';
    Object.values(ch.sections).sort((a, b) => a.order - b.order).forEach(section => {
        const sectionDiv = document.createElement('div');
        sectionDiv.className = 'section-item';
        sectionDiv.dataset.id = section.id;

        const statusLabel = { pending: '待生成', generating: '生成中', done: '已完成', regenerating: '待重生成', failed: '失败' }[section.contentStatus] || '待生成';
        const statusClass = { done: 'done', generating: 'generating', regenerating: 'regenerating', failed: 'failed' }[section.contentStatus] || 'pending';

        const titleEl = document.createElement('div');
        titleEl.className = 'section-item__title';
        titleEl.textContent = `📍 ${section.title || '第' + section.order + '节'}`;

        const statusEl = document.createElement('div');
        statusEl.className = 'section-item__status';

        const tagEl = document.createElement('span');
        tagEl.className = `status-tag status-tag--${statusClass}`;
        tagEl.textContent = statusLabel;
        statusEl.appendChild(tagEl);

        if (section.wordCount) {
            const wordsEl = document.createElement('span');
            wordsEl.className = 'section-words';
            wordsEl.textContent = `${section.wordCount}字`;
            statusEl.appendChild(wordsEl);
        }

        const actionsEl = document.createElement('div');
        actionsEl.className = 'section-item__actions';

        const regenBtn = document.createElement('button');
        regenBtn.textContent = '重新生成';
        regenBtn.addEventListener('click', () => regenerateSection(chapterId, section.id));

        const delBtn = document.createElement('button');
        delBtn.textContent = '删除';
        delBtn.addEventListener('click', () => deleteSection(chapterId, section.id));

        actionsEl.appendChild(regenBtn);
        actionsEl.appendChild(delBtn);

        sectionDiv.appendChild(titleEl);
        sectionDiv.appendChild(statusEl);
        sectionDiv.appendChild(actionsEl);
        container.appendChild(sectionDiv);
    });
}

// 重新生成某一节
async function regenerateSection(chapterId, sectionId) {
    // 检查是否有后续节
    const n = state.novels[state.currentNovelId];
    const ch = n?.chapters?.[chapterId];
    const sections = ch?.sections || {};
    const currentSection = sections[sectionId];
    
    if (!currentSection) return;
    
    const currentOrder = currentSection.order || 0;
    let subsequentWithContent = [];
    
    for (const sec of Object.values(sections)) {
        if (sec.order > currentOrder && sec.contentStatus === 'done') {
            subsequentWithContent.push(sec);
        }
    }
    
    // 如果有后续节，弹出确认
    if (subsequentWithContent.length > 0) {
        const msg = `重新生成将影响后续 ${subsequentWithContent.length} 节的内容，需要重新生成。\n\n是否继续？`;
        if (!confirm(msg)) return;
    }
    
    try {
        toast('开始生成节内容...', 'info');
        const resp = await api('POST', '/api/generate/section-content', {
            projectId: state.currentNovelId,
            chapterId: chapterId,
            sectionId: sectionId,
            markSubsequent: true
        });
        
        // 更新本地状态
        if (n?.chapters?.[chapterId]?.sections?.[sectionId]) {
            n.chapters[chapterId].sections[sectionId] = resp.data;
        }
        
        // 刷新节列表
        await renderChapterSections(chapterId);
        toast('节内容生成成功！', 'success');
        
        // 如果有受影响的节，提示用户
        if (resp.data.affectedSubsequent?.length > 0) {
            toast(`已标记 ${resp.data.affectedSubsequent.length} 个后续节待重生成`, 'warning');
        }
    } catch (e) {
        toast('生成失败: ' + e.message, 'error');
    }
}

// 删除某一节
async function deleteSection(chapterId, sectionId) {
    if (!confirm('确定删除这一节吗？')) return;
    
    try {
        await api('DELETE', `/api/projects/${state.currentNovelId}/chapters/${chapterId}/sections/${sectionId}`);
        
        // 更新本地状态
        const n = state.novels[state.currentNovelId];
        if (n?.chapters?.[chapterId]?.sections?.[sectionId]) {
            delete n.chapters[chapterId].sections[sectionId];
        }
        
        // 刷新节列表
        await renderChapterSections(chapterId);
        toast('节已删除', 'success');
    } catch (e) {
        toast('删除失败: ' + e.message, 'error');
    }
}

// 使用AI生成节摘要
async function genSectionOutlines() {
    if (!state.currentChapterId) {
        toast('请先选择一个章节', 'warning');
        return;
    }
    
    if (!state.modelConnected) {
        toast('请先连接模型服务', 'warning');
        return;
    }
    
    const n = state.novels[state.currentNovelId];
    const ch = n?.chapters?.[state.currentChapterId];
    if (!ch) return;
    
    const targetWordCount = parseInt(document.getElementById('chWordCount').value) || 3000;
    const sectionWordCount = parseInt(document.getElementById('sectionWordCount').value) || 1500;
    const outline = document.getElementById('chOutline').value.trim();
    
    if (!outline) {
        toast('请先输入章节大纲', 'warning');
        return;
    }
    
    try {
        toast('正在生成节摘要...', 'info');
        
        const resp = await api('POST', '/api/generate/section-outlines', {
            projectId: state.currentNovelId,
            chapterId: state.currentChapterId,
            targetWordCount: targetWordCount,
            sectionWordCount: sectionWordCount
        });
        
        const sections = resp.data.sections;
        
        // 更新节摘要到章节数据
        if (!n.chapters[state.currentChapterId].sections) {
            n.chapters[state.currentChapterId].sections = {};
        }
        
        sections.forEach(sec => {
            n.chapters[state.currentChapterId].sections[sec.order] = {
                id: String(sec.order),
                title: sec.title || `第${sec.order}节`,
                outline: sec.outline || '',
                content: '',
                contentStatus: 'pending',
                wordCount: sectionWordCount,
                order: sec.order
            };
        });
        
        // 刷新节列表
        await renderChapterSections(state.currentChapterId);
        
        // 强制刷新章节数据，确保UI同步
        await loadNovel(state.currentNovelId);
        
        // 显示预览
        const previewDiv = document.getElementById('sectionsPreview');
        const previewContent = document.getElementById('sectionsPreviewContent');
        if (previewDiv) previewDiv.style.display = 'block';
        if (previewContent) {
            previewContent.innerHTML = sections.map(s => `
                <div style="margin-bottom:8px;padding:6px;background:white;border-radius:4px;">
                    <strong>${escapeHtml(s.title || '第' + s.order + '节')}</strong><br>
                    <span style="color:#666;">${escapeHtml(s.outline || '')}</span>
                </div>
            `).join('');
        }
        
        toast(`已生成 ${sections.length} 节摘要，可手动调整后再拆分`, 'success');
    } catch (e) {
        toast('生成节摘要失败: ' + e.message, 'error');
    }
}

// 拆分当前章节为多个节
async function splitCurrentChapter() {
    if (!state.currentChapterId) {
        toast('请先选择一个章节', 'warning');
        return;
    }
    
    const n = state.novels[state.currentNovelId];
    const ch = n?.chapters?.[state.currentChapterId];
    if (!ch) return;
    
    const targetWordCount = parseInt(document.getElementById('chWordCount').value) || 3000;
    const sectionWordCount = parseInt(document.getElementById('sectionWordCount').value) || 1500;
    
    // 检查是否已有节摘要，没有则先生成
    let existingSections = Object.values(n.chapters[state.currentChapterId]?.sections || {});
    if (existingSections.length === 0) {
        toast('正在先生成节摘要...', 'info');
        try {
            const outlineResp = await api('POST', '/api/generate/section-outlines', {
                projectId: state.currentNovelId,
                chapterId: state.currentChapterId,
                targetWordCount: targetWordCount,
                sectionWordCount: sectionWordCount
            });
            existingSections = outlineResp.data.sections || [];
        } catch (e) {
            toast('生成节摘要失败，将按字数直接拆分: ' + e.message, 'warning');
        }
    }
    
    try {
        const resp = await api('POST', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}/sections/split`, {
            targetWordCount: targetWordCount,
            sectionWordCount: sectionWordCount,
            sectionOutlines: existingSections.length > 0 ? existingSections : undefined
        });
        
        // 更新本地状态
        if (n.chapters[state.currentChapterId]) {
            n.chapters[state.currentChapterId].sections = {};
            resp.data.sections.forEach(s => {
                n.chapters[state.currentChapterId].sections[s.id] = s;
            });
        }
        
        // 显示预览
        const previewDiv = document.getElementById('sectionsPreview');
        const previewContent = document.getElementById('sectionsPreviewContent');
        const hint = document.getElementById('sectionCountHint');
        
        if (hint) hint.textContent = `将拆分为 ${resp.data.sectionCount} 节`;
        
        if (previewContent) {
            previewContent.innerHTML = resp.data.sections.map(s => `
                <div style="margin-bottom:8px;padding:6px;background:white;border-radius:4px;">
                    <strong>${escapeHtml(s.title || '')}</strong> (${escapeHtml(s.wordCount || 0)}字)<br>
                    <span style="color:#666;">${escapeHtml(s.outline || '')}</span>
                </div>
            `).join('');
            previewDiv.style.display = 'block';
        }
        
        // 刷新章节列表
        renderChapterList();
        
        toast(`已拆分为 ${resp.data.sectionCount} 节`, 'success');
    } catch (e) {
        toast('拆分失败: ' + e.message, 'error');
    }
}

// 选中章节时更新节拆分提示
function updateSectionSplitHint() {
    const n = state.novels[state.currentNovelId];
    const ch = n?.chapters?.[state.currentChapterId];
    if (!ch) return;
    
    const hint = document.getElementById('sectionCountHint');
    if (!hint) return;
    
    // 使用章节字数而不是大纲长度来估算节数
    const chapterWordCount = parseInt(document.getElementById('chWordCount').value) || ch.wordCount || 3000;
    const sectionWordCount = parseInt(document.getElementById('sectionWordCount').value) || 1500;
    const estimatedSections = Math.max(1, Math.ceil(chapterWordCount / sectionWordCount));
    
    hint.textContent = `约 ${estimatedSections} 节`;
}

async function selectChapter(id) {
    // 批量生成过程中禁止切换章节
    if (state.isGeneratingAll) {
        toast('正在批量生成中，请稍后切换章节', 'warning');
        return;
    }
    
    // 如果设置面板开着，先关闭并切换到大纲视图
    if (!document.getElementById('viewNovelSettings').classList.contains('editor--hidden')) {
        state.currentTab = 'outline';
        hideNovelSettings();
    }

    // 先保存当前章节的 requirement（防止切换时丢失）
    if (state.currentChapterId && state.currentChapterId !== id) {
        const curCh = state.novels[state.currentNovelId]?.chapters?.[state.currentChapterId];
        if (curCh) {
            const req = document.getElementById('chRequirement').value.trim() || null;
            curCh.requirement = req;
            // 同时保存到服务器
            api('PUT', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`, {
                requirement: req
            }).catch(() => {}); // 静默失败，不阻断切换
        }
    }

    state.currentChapterId = id;
    const n = state.novels[state.currentNovelId];
    const ch = n?.chapters?.[id];
    if (!ch) return;

    // 更新选中状态
    document.querySelectorAll('.chapter-item').forEach(el =>
        el.classList.toggle('active', el.dataset.id === id)
    );

    // 填充表单
    document.getElementById('chTitle').value = ch.title || '';
    document.getElementById('chOutline').value = ch.outline || ch.synopsis || ch.plot || '';
    const defaultWordCount = ch.wordCount || n.perChapterWords || '';
    document.getElementById('chWordCount').value = defaultWordCount;
    document.getElementById('chRequirement').value = ch.requirement || '';
    
    // 更新节拆分提示
    setTimeout(updateSectionSplitHint, 100);

    // 状态
    const statusLabel = { pending: '未确认', editing: '编辑中', confirmed: '已确认' }[ch.outlineStatus];
    document.getElementById('outlineStatusTag').textContent = statusLabel;
    document.getElementById('outlineStatusTag').className = 'status-tag status-tag--' + ch.outlineStatus;
    document.getElementById('outlineStatusText').textContent =
        ch.outlineStatus === 'confirmed' ? '大纲已确认，可以生成章节内容' : '确认大纲后可生成章节内容';

    // 字数提示
    updateChWordCountHint();

    // 清除节摘要预览（切换章节时重置）
    const previewDiv = document.getElementById('sectionsPreview');
    const previewContent = document.getElementById('sectionsPreviewContent');
    if (previewDiv) previewDiv.style.display = 'none';
    if (previewContent) previewContent.innerHTML = '';

    // 内容视图（从 API 加载）
    if (state.currentTab === 'content') {
        api('GET', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`)
            .then(resp => {
                const ch = resp.data;
                // 如果章节有sections且有内容，合并显示
                if (ch.sections && Object.values(ch.sections).some(s => s.content)) {
                    const combined = Object.values(ch.sections)
                        .sort((a, b) => a.order - b.order)
                        .map(s => s.content || '')
                        .filter(Boolean)
                        .join('\n\n');
                    document.getElementById('chContent').value = combined;
                } else {
                    document.getElementById('chContent').value = ch.content || '';
                }
            });
    }

    updateBtnStates(ch);

    // 确保章节的节列表被渲染（如果章节已展开）
    const sectionContainer = document.getElementById(`sections-${id}`);
    if (sectionContainer && sectionContainer.style.display !== 'none') {
        renderChapterSections(id);
    }

    // 如果章节有节摘要，恢复预览显示
    const sections = ch?.sections;
    if (sections && Object.keys(sections).length > 0) {
        const sectionArray = Object.values(sections).sort((a, b) => a.order - b.order);
        const previewDiv = document.getElementById('sectionsPreview');
        const previewContent = document.getElementById('sectionsPreviewContent');
        if (previewDiv) previewDiv.style.display = 'block';
        if (previewContent) {
            previewContent.innerHTML = sectionArray.map(s => `
                <div style="margin-bottom:8px;padding:6px;background:white;border-radius:4px;">
                    <strong>${escapeHtml(s.title || '第' + s.order + '节')}</strong><br>
                    <span style="color:#666;">${escapeHtml(s.outline || '')}</span>
                </div>
            `).join('');
        }
    }
}

function updateBtnStates(ch) {
    const isConfirmed = ch.outlineStatus === 'confirmed';
    const hasSectionsContent = ch.sections && Object.values(ch.sections).some(s => s.contentStatus === 'done' && s.content);
    const hasContent = hasSectionsContent || (ch.contentStatus === 'done' && ch.content);
    document.getElementById('btnGenContent').disabled = !isConfirmed;
    document.getElementById('btnRegen').disabled = !hasContent;
}

function updateChWordCountHint() {
    const target = getPerChapterTarget();
    const hint = document.getElementById('chWordCountHint');
    if (target) {
        hint.innerHTML = `默认每章 ${target.toLocaleString()} 字`;
    } else {
        hint.textContent = '未设置每章目标字数';
    }
}

function clearChapterEditor() {
    ['chTitle', 'chOutline'].forEach(id => {
        document.getElementById(id).value = '';
    });
    document.getElementById('chWordCount').value = '';
    document.getElementById('outlineStatusTag').textContent = '未确认';
    document.getElementById('outlineStatusTag').className = 'status-tag status-tag--pending';
    document.getElementById('outlineStatusText').textContent = '确认大纲后可生成章节内容';
}

// ==================== 标签页 ====================
function switchTab(el) {
    if (!el) return;

    // 如果在设置视图，先退出
    if (!document.getElementById('viewNovelSettings').classList.contains('editor--hidden')) {
        hideNovelSettings();
    }

    document.querySelectorAll('.tab').forEach(t => t.classList.remove('tab--active'));
    el.classList.add('tab--active');
    const tab = el.dataset.tab;
    state.currentTab = tab;

    document.getElementById('tabOutline').classList.toggle('editor--hidden', tab !== 'outline');
    document.getElementById('tabContent').classList.toggle('editor--hidden', tab !== 'content');
    document.getElementById('tabExport').classList.toggle('editor--hidden', tab !== 'export');

    if (tab === 'content') {
        // 从 API 读取章节内容（content 存在文件中）
        if (state.currentChapterId) {
            api('GET', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`)
                .then(resp => {
                    const ch = resp.data;
                    // 如果章节有sections且有内容，合并显示
                    if (ch.sections && Object.values(ch.sections).some(s => s.content)) {
                        const combined = Object.values(ch.sections)
                            .sort((a, b) => a.order - b.order)
                            .map(s => s.content || '')
                            .filter(Boolean)
                            .join('\n\n');
                        document.getElementById('chContent').value = combined;
                    } else {
                        document.getElementById('chContent').value = ch.content || '';
                    }
                });
        }
    }

    if (tab === 'export') {
        const n = state.novels[state.currentNovelId];
        if (n) {
            document.getElementById('exportFilename').value = n.title;
            const done = Object.values(n.chapters || {}).filter(c => c.contentStatus === 'done').length;
            document.getElementById('exportRangeHint').textContent = `（${done}章节已完成）`;
        }
    }
}

// ==================== 内容操作 ====================
async function saveContent() {
    if (!state.currentNovelId || !state.currentChapterId) return;
    const ch = getCurrentChapter();
    if (!ch) return;

    try {
        const text = document.getElementById('chContent').value;
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`, {
            content: text,
            contentStatus: text.trim() ? 'done' : 'empty'
        });
        ch.content = text;
        ch.contentStatus = text.trim() ? 'done' : 'empty';
        ch.wordCount = text.length;
        renderChapterList();
        toast('内容已保存', 'success');
    } catch (e) {
        toast('保存失败: ' + e.message, 'error');
    }
}

// ==================== 大纲操作 ====================
async function saveOutline() {
    if (!state.currentNovelId || !state.currentChapterId) return;
    const ch = getCurrentChapter();
    if (!ch) return;

    try {
        const wordCountInput = parseInt(document.getElementById('chWordCount').value);

        const requirement = document.getElementById('chRequirement').value.trim();

        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`, {
            title: document.getElementById('chTitle').value,
            outline: document.getElementById('chOutline').value,
            wordCount: wordCountInput || null,
            requirement: requirement || null,
            outlineStatus: ch.outlineStatus === 'confirmed' ? 'confirmed' : 'editing'
        });

        // 更新本地状态
        Object.assign(ch, {
            title: document.getElementById('chTitle').value,
            outline: document.getElementById('chOutline').value,
            wordCount: wordCountInput || null,
            requirement: requirement || null,
            outlineStatus: ch.outlineStatus === 'confirmed' ? 'confirmed' : 'editing'
        });

        renderChapterList();
        updateNovelCard(state.novels[state.currentNovelId]);
        
        // 如果修改了字数，同步更新小说设置
        if (wordCountInput) {
            await syncNovelSettingsFromChapter(state.currentChapterId, wordCountInput);
        }
        
        toast('大纲已保存', 'success');
    } catch (e) {
        toast('保存失败: ' + e.message, 'error');
    }
}

async function confirmOutline() {
    const ch = getCurrentChapter();
    if (!ch || ch.outlineStatus === 'confirmed') return;
    
    // 检查前面章节是否都已确认
    const n = state.novels[state.currentNovelId];
    const allCh = Object.values(n?.chapters || {});
    const sortedCh = allCh.sort((a, b) => (a.order || 0) - (b.order || 0));
    const currentIdx = sortedCh.findIndex(c => c.id === ch.id);
    
    for (let i = 0; i < currentIdx; i++) {
        if (sortedCh[i].outlineStatus !== 'confirmed') {
            toast(`请先确认第${sortedCh[i].order}章的大纲`, 'warning');
            return;
        }
    }

    try {
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`, {
            outlineStatus: 'confirmed'
        });
        ch.outlineStatus = 'confirmed';
        document.getElementById('outlineStatusTag').textContent = '已确认';
        document.getElementById('outlineStatusTag').className = 'status-tag status-tag--confirmed';
        document.getElementById('outlineStatusText').textContent = '大纲已确认，可以生成章节内容';
        renderChapterList();
        updateBtnStates(ch);
        toast('大纲已确认', 'success');
    } catch (e) {
        toast('确认失败: ' + e.message, 'error');
    }
}

// ==================== 生成提示词 ====================
function buildPrompt(forContent) {
    const n = state.novels[state.currentNovelId];
    const ch = getCurrentChapter();
    if (!n || !ch) return '';

    const prev = Object.values(n.chapters)
        .filter(c => c.order < ch.order && c.contentStatus === 'done')
        .sort((a, b) => a.order - b.order);

    const chapterWordTarget = ch.wordCount || getPerChapterTarget();

    let prompt = '';

    // ========== System Prompt ==========
    // 用户填写的世界观是完整的系统级设定，包含Role/Mission等，应放在最前面
    prompt += `System Prompt (系统设定)\n`;
    if (n.world) {
        // 用户填写了世界观，直接使用用户的系统级设定
        prompt += `${n.world}\n`;
    } else {
        // 使用默认的系统级设定
        prompt += `Role: 你是一位专业的小说创作助手，擅长根据给定的大纲和要求，创作高质量、情节丰富、人物鲜明的故事内容。\n`;
        if (n.style) prompt += `Writing Style: ${n.style}\n`;
    }
    
    if (forContent) {
        prompt += `\nCore Task: 根据用户提供的小说信息和章节大纲，创作完整的章节正文内容。\n`;
        prompt += `Constraints:\n`;
        prompt += `- 直接输出正文，不要前缀后缀\n`;
        prompt += `- 保持文风一致\n`;
        prompt += `- 注意感官细节和心理描写\n`;
        prompt += `- 严格遵循章节大纲设定\n`;
        prompt += `- 目标字数：约${chapterWordTarget ? chapterWordTarget.toLocaleString() : '3000'}字\n`;
        if (ch.requirement?.trim()) {
            prompt += `- 创作要求：${ch.requirement.trim()}\n`;
        }
    } else {
        prompt += `Core Task: 根据用户提供的故事设定和章节要求，拟定详尽的章节大纲。\n`;
        prompt += `Constraints:\n`;
        prompt += `- 大纲需包含：章节主题、情节发展、关键事件\n`;
        prompt += `- 每个章节概要控制在200字以内\n`;
        prompt += `- 直接输出大纲内容，不要额外解释\n`;
    }
    prompt += '\n';

    // ========== User Prompt ==========
    // 用户级：标题、主线、人物
    prompt += `User Prompt (用户指令)\n`;
    prompt += `\n`;

    // 小说基本信息
    prompt += `【小说基本信息】\n`;
    prompt += `标题：${n.title}\n`;
    if (n.plot) prompt += `主线剧情：${n.plot}\n`;
    if (n.chars) prompt += `主要人物：${n.chars}\n`;
    prompt += '\n';

    // 前置章节摘要
    if (prev.length > 0 && document.getElementById('cfgIncludePrev').checked) {
        prompt += `【前置章节摘要】(已完成的章节，仅供参考)\n`;
        prev.forEach(p => {
            const summary = (p.outline || p.synopsis || p.plot || '暂无').substring(0, 150);
            prompt += `第${p.order}章 "${p.title}"：${summary}...\n`;
        });
        prompt += '\n';
    }

    // 当前章节信息
    prompt += `【当前章节】\n`;
    prompt += `章节序号：第${ch.order}章\n`;
    prompt += `章节标题：${ch.title || '待定'}\n`;
    
    // 如果有节摘要，显示第1节的摘要（预览只显示第1节）
    const sections = ch.sections ? Object.values(ch.sections).sort((a,b) => a.order - b.order) : [];
    const firstSection = sections.length > 0 ? sections[0] : null;
    
    if (firstSection?.outline) {
        prompt += `【本章分为 ${sections.length} 节】\n`;
        prompt += `--- 第1节 "${firstSection.title}" 的摘要 ---\n`;
        prompt += `${firstSection.outline}\n`;
        prompt += `（共${sections.length}节，其余${sections.length-1}节在生成时自动包含）\n`;
    } else if (ch.outline || ch.synopsis || ch.plot) {
        prompt += `章节大纲：${ch.outline || ch.synopsis || ch.plot}\n`;
    }
    if (chapterWordTarget) {
        prompt += `目标字数：约${chapterWordTarget.toLocaleString()}字\n`;
    }
    prompt += '\n';

    // 具体任务
    if (forContent) {
        prompt += `【任务】\n`;
        prompt += `请根据以上小说设定和本章大纲，创作第${ch.order}章的完整正文内容。\n`;
        prompt += `要求：\n`;
        prompt += `1. 严格遵循章节大纲设定\n`;
        prompt += `2. 叙事流畅，描写细腻\n`;
        prompt += `3. 目标字数：约${chapterWordTarget ? chapterWordTarget.toLocaleString() : '3000'}字\n`;
        if (ch.requirement?.trim()) {
            prompt += `4. 特别要求：${ch.requirement.trim()}\n`;
        }
        prompt += `\n请开始创作：\n`;
    } else {
        prompt += `【任务】\n`;
        prompt += `请根据以上小说设定，为第${ch.order}章拟定一份详尽的大纲。\n`;
        prompt += `大纲应包含：\n`;
        prompt += `- 章节主题\n`;
        prompt += `- 情节发展脉络\n`;
        prompt += `- 关键事件和转折点\n`;
        prompt += `- 章节约${chapterWordTarget ? chapterWordTarget.toLocaleString() : '2000'}字的内容概要\n`;
        prompt += `\n请直接输出大纲：\n`;
    }

    return prompt;
}
// ==================== 生成大纲 ====================
async function batchConfirmOutlines() {
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    const n = state.novels[state.currentNovelId];
    if (!n) return;

    let confirmed = 0;
    for (const ch of Object.values(n.chapters)) {
        if (ch.outlineStatus !== 'confirmed' && (ch.outline || ch.synopsis || ch.plot)) {
            try {
                await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${ch.id}`, {
                    outlineStatus: 'confirmed'
                });
                ch.outlineStatus = 'confirmed';
                confirmed++;
            } catch (e) {
                console.error('confirm error:', e.message);
            }
        }
    }
    renderOutlineTable();
    toast(`已确认 ${confirmed} 章大纲`, 'success');
}

async function batchUnconfirmOutlines() {
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    const n = state.novels[state.currentNovelId];
    if (!n) return;

    let unconfirmed = 0;
    for (const ch of Object.values(n.chapters)) {
        if (ch.outlineStatus === 'confirmed') {
            try {
                await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${ch.id}`, {
                    outlineStatus: 'editing'
                });
                ch.outlineStatus = 'editing';
                unconfirmed++;
            } catch (e) {
                console.error('unconfirm error:', e.message);
            }
        }
    }
    renderOutlineTable();
    toast(`已取消确认 ${unconfirmed} 章大纲`, 'success');
}

async function batchGenOutlines() {
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先创建或选择一个项目', 'warning'); return; }

    toast('正在批量生成大纲（整体生成，确保连贯性）...', '');
    const btn = document.querySelector('[onclick="batchGenOutlines()"]');
    if (btn) { btn.disabled = true; }

    try {
        const resp = await api('POST', '/api/generate/batch-outlines', {
            novel_id: state.currentNovelId,
            temperature: parseFloat(document.getElementById('tempShow').textContent),
            top_p: parseFloat(document.getElementById('toppShow').textContent),
            max_tokens: parseInt(document.getElementById('cfgCtx').value) || 16384
        });

        // 始终显示原始输出区域
        document.getElementById('rawOutputPanel').style.display = 'block';
        
        if (resp.data) {
            // 刷新项目数据
            await switchProject(state.currentNovelId);
            toast(`批量生成成功: ${resp.data.generated_count}/${resp.data.total_count} 章`, 'success');
            // 显示原始输入输出
            showRawOutput(resp.data.prompt || '', resp.data.raw_response || '');
        } else {
            // resp是错误响应
            showRawOutput('', resp.raw_output || resp.message || '未知错误');
        }
    } catch (e) {
        // 无论成功失败，都显示原始输出
        document.getElementById('rawOutputPanel').style.display = 'block';
        showRawOutput(e.prompt || e.raw_prompt || '', e.raw_output || e.raw_response || '');
        toast('批量生成完成，请查看原始输入输出', 'warning');
        console.error('batch gen error:', e);
    } finally {
        if (btn) { btn.disabled = false; }
    }
}

async function clearAllOutlines() {
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    if (!confirm('确定清空所有章节的大纲和标题吗？（用于重新生成）')) return;

    const novel = state.novels[state.currentNovelId];
    if (!novel || !novel.chapters) return;

    let cleared = 0;
    for (const ch of Object.values(novel.chapters)) {
        if (ch.outline || ch.title) {
            await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${ch.id}`, {
                title: '',
                outline: ''
            });
            cleared++;
        }
    }

    await switchProject(state.currentNovelId);
    toast(`已清空 ${cleared} 章大纲和标题`, 'success');
}

async function clearAllContent() {
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    if (!confirm('确定清空所有章节的正文吗？（大纲和标题会保留）\n此操作不可恢复！')) return;

    try {
        const resp = await api('DELETE', `/api/projects/${state.currentNovelId}/content`);
        const cleared = resp.data?.cleared || 0;
        await switchProject(state.currentNovelId);
        toast(`已清空 ${cleared} 章的正文内容`, 'success');
    } catch (e) {
        toast('清空失败: ' + e.message, 'error');
    }
}


async function previewBatchPrompt() {
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先创建或选择一个项目', 'warning'); return; }

    try {
        // 获取当前表单值
        const formData = {
            world: document.getElementById('nsWorld').value,
            style: document.getElementById('nsStyle').value,
            plot: document.getElementById('nsPlot').value,
            chars: document.getElementById('nsChars').value
        };
        
        const resp = await fetch(`/api/generate/batch-outlines/preview?novel_id=${state.currentNovelId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(formData)
        });
        const data = await resp.json();
        
        if (data.prompt) {
            document.getElementById('promptPreview').value = '【批量生成提示词】\n' + data.prompt;
            toast(`待生成${data.pending_count}章节，预览已更新`, 'info');
        } else {
            document.getElementById('promptPreview').value = data.message || '无提示词';
            toast(data.message || '无待生成章节', 'info');
        }
    } catch (e) {
        toast('预览失败: ' + e.message, 'error');
    }
}

async function previewChapterPrompt(type) {
    type = type || 'content';  // 默认预览内容提示词
    
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先创建或选择一个项目', 'warning'); return; }
    
    const outline = document.getElementById('chOutline').value.trim();
    const requirement = document.getElementById('chRequirement').value.trim();
    
    if (!outline && !requirement) {
        toast('请先输入大纲或要求', 'warning');
        return;
    }
    
    const typeLabel = type === 'outline' ? '大纲' : '内容';
    
    try {
        const resp = await api('POST', '/api/generate/chapter-prompt/preview', {
            novel_id: state.currentNovelId,
            chapter_id: state.currentChapterId,
            outline: outline,
            requirement: requirement,
            type: type  // 传递类型参数
        });
        
        if (resp.prompt) {
            // 全部展现，不截断
            document.getElementById('promptPreview').value =
                '【' + typeLabel + '提示词】\n\n' + resp.prompt;
            toast(typeLabel + '提示词预览已更新', 'info');
        } else {
            document.getElementById('promptPreview').value = resp.message || '无提示词';
        }
    } catch (e) {
        toast('预览失败: ' + e.message, 'error');
    }
}

async function regenerateOutput() {
    const prompt = document.getElementById('rawPrompt').value.trim();
    if (!prompt) {
        toast('提示词为空', 'warning');
        return;
    }
    
    if (!state.modelConnected) {
        toast('请先连接模型服务', 'warning');
        return;
    }
    
    toast('正在生成...', '');
    
    try {
        const resp = await api('POST', '/api/generate/raw', {prompt: prompt});
        document.getElementById('rawResponse').value = resp.data?.content || '(无输出)';
        toast('生成完成，请手动解析', 'success');
    } catch (e) {
        toast('生成失败: ' + e.message, 'error');
    }
}

async function manualParse() {
    const rawText = document.getElementById('rawResponse').value.trim();
    if (!rawText) {
        toast('请先有原始输出内容', 'warning');
        return;
    }
    
    const novelId = state.currentNovelId;
    if (!novelId) {
        toast('请先选择一个项目', 'warning');
        return;
    }
    
    try {
        const resp = await api('POST', '/api/parse/outlines', {
            text: rawText,
            novel_id: novelId
        });
        
        if (resp.data && resp.data.outlines) {
            // 填充解析到各章节
            const outlines = resp.data.outlines;
            let filled = 0;
            for (const [order, content] of Object.entries(outlines)) {
                const chapter = Object.values(state.novels[novelId]?.chapters || {})
                    .find(c => c.order === parseInt(order));
                if (chapter) {
                    document.getElementById('chOutline').value = content;
                    // 自动填充第1个匹配的章节
                    selectChapter(chapter.id);
                    filled++;
                    break; // 只填充第一个，等待用户确认
                }
            }
            toast(`解析成功 ${resp.data.count} 章，已填充第1章，请检查`, 'success');
        } else {
            toast('解析失败', 'error');
        }
    } catch (e) {
        toast('解析失败: ' + e.message, 'error');
    }
}

function toggleRawOutput() {
    const content = document.getElementById('rawOutputContent');
    const toggle = document.getElementById('rawOutputToggle');
    if (content.style.display === 'none') {
        content.style.display = 'block';
        toggle.textContent = '▲';
    } else {
        content.style.display = 'none';
        toggle.textContent = '▼';
    }
}

function showRawOutput(prompt, response) {
    const panel = document.getElementById('rawOutputPanel');
    panel.style.display = 'block';
    document.getElementById('rawPrompt').value = prompt || '(无)';
    document.getElementById('rawResponse').value = response || '(无)';
    // 自动展开
    document.getElementById('rawOutputContent').style.display = 'block';
    document.getElementById('rawOutputToggle').textContent = '▲';
}

async function genOutline() {    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先创建或选择一个项目', 'warning'); return; }
    const ch = getCurrentChapter();
    if (!ch) { toast('请先选择一个章节', 'warning'); return; }
    const prompt = buildPrompt(false);
    document.getElementById('promptPreview').innerHTML =
        '<span style="color:var(--accent);">生成大纲提示词：</span><br>' +
        escapeHtml(prompt.substring(0, 100)).replace(/\n/g, '<br>') + '...';

    toast('正在生成大纲...', '');
    const btn = document.getElementById('btnGenOutline');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span>';

    try {
        const resp = await api('POST', '/api/generate/outline', {
            novel_id: state.currentNovelId,
            chapter_id: state.currentChapterId,
            prompt,
            temperature: parseFloat(document.getElementById('tempShow').textContent),
            top_p: parseFloat(document.getElementById('toppShow').textContent),
            max_tokens: parseInt(document.getElementById('cfgCtx').value) || 8192
        });

        // 解析 AI 返回的大纲
        const text = resp.data.generated;
        const outline = parseAndFillOutline(text);
        // 填充表单
        document.getElementById('chTitle').value = outline.title || '';
        document.getElementById('chOutline').value = outline.outline || outline.synopsis || outline.plot || '';
        // 保存到后端
        const newOutline = document.getElementById('chOutline').value;
        const newTitle = outline.title || ch.title;
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`, {
            title: newTitle,
            outline: newOutline,
            outlineStatus: 'editing'
        });
        // 更新本地状态
        ch.title = newTitle;
        ch.outline = newOutline;
        ch.outlineStatus = 'editing';
        renderChapterList();
        updateBtnStates(ch);
        toast('大纲生成完成', 'success');
    } catch (e) {        toast('生成失败: ' + e.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = '🤖 生成大纲';
    }
}

let _batchGenAllActive = false;

async function batchGenAll() {
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先创建或选择一个项目', 'warning'); return; }
    
    if (_batchGenAllActive) {
        toast('批量生成正在进行中...', 'warning');
        return;
    }
    
    const force = document.getElementById('forceGenAll').checked;
    const confirmMsg = force
        ? '⚠️ 确认要强制重新生成所有章节内容吗？\n原有正文将被覆盖！\n\n确定要继续吗？'
        : '确定要一键生成所有章节内容吗？（已有正文的章节将被跳过）\n\n此过程可能需要较长时间，是否继续？';
    if (!confirm(confirmMsg)) {
        return;
    }
    
    _batchGenAllActive = true;
    state.isGeneratingAll = true;
    
    // 显示进度区域
    document.getElementById('batchProgressArea').style.display = 'block';
    document.getElementById('btnBatchGenAll').disabled = true;
    document.getElementById('btnStopGen').disabled = false;
    
    const projectId = state.currentNovelId;
    const targetWordCount = parseInt(document.getElementById('chWordCount').value) || 3000;
    const sectionWordCount = parseInt(document.getElementById('sectionWordCount').value) || 1500;
    
    try {
        // 启动批量生成
        const resp = await fetch('/api/generate/batch-all/start', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({projectId, targetWordCount, sectionWordCount, force})
        });
        const data = await resp.json();

        if (data.error) {
            toast('启动失败: ' + data.message, 'error');
            return;
        }

        // 轮询进度
        await pollBatchGenProgress();
        
    } catch (e) {
        toast('启动失败: ' + e.message, 'error');
    } finally {
        _batchGenAllActive = false;
        state.isGeneratingAll = false;
        document.getElementById('btnBatchGenAll').disabled = false;
        document.getElementById('btnStopGen').disabled = true;
    }
}

async function pollBatchGenProgress() {
    // 轮询后端进度状态
    const maxWait = 600; // 最多等10分钟
    let waited = 0;
    let lastMessage = '';
    
    updateProgress('正在生成所有章节内容...', 0);
    
    while (_batchGenAllActive && waited < maxWait) {
        await new Promise(r => setTimeout(r, 2000));
        waited += 2;
        
        try {
            const resp = await fetch('/api/generate/batch-all/status');
            const data = await resp.json();
            
            if (data.data) {
                const status = data.data;
                if (!status.active) {
                    // 生成已结束
                    break;
                }
                
                // 更新进度信息
                const stepLabels = {
                    'outline': '生成大纲',
                    'split': '拆分小节',
                    'section_outline': '生成节摘要',
                    'content': '生成正文'
                };
                
                const stepLabel = stepLabels[status.current_step] || status.current_step || '';
                const message = status.message || '生成中...';
                
                // 计算进度：优先用后端返回的真实进度，否则用已完成章节数估算
                const totalChapters = status.total_chapters || 1;
                const completed = status.completed_chapters || 0;
                let progress = status.progress_pct || 0;
                if (progress === 0 && totalChapters > 0) {
                    // 用章节进度估算，保留5%给最后阶段
                    progress = Math.round((completed / totalChapters) * 95);
                }
                progress = Math.min(95, Math.max(0, progress));
                
                updateProgress(`${stepLabel}：${message}`, progress);
                lastMessage = message;
            }
        } catch (e) {
            console.error('查询进度失败:', e);
        }
        
        // 超时检测
        if (waited >= 300 && lastMessage === '') {
            updateProgress(`生成中...（已等待${waited}秒）`, (waited / maxWait) * 95);
        }
    }
    
    // 刷新项目数据
    await loadNovel(state.currentNovelId);
    updateProgress('生成完成！', 100);
    toast('所有章节内容生成完成', 'success');
    _batchGenAllActive = false;
    state.isGeneratingAll = false;
    document.getElementById('btnBatchGenAll').disabled = false;
    document.getElementById('btnStopGen').disabled = true;
    
    // 3秒后隐藏进度条
    setTimeout(() => {
        document.getElementById('batchProgressArea').style.display = 'none';
    }, 3000);
}

function updateProgress(text, percent) {
    document.getElementById('batchProgressText').textContent = text;
    document.getElementById('batchProgressBar').style.width = percent + '%';
    document.getElementById('batchProgressPercent').textContent = Math.round(percent) + '%';
    // 有进度时显示旋转动画，无进度时停止
    const spinner = document.getElementById('batchProgressSpinner');
    if (spinner) {
        if (percent < 100 && percent > 0) {
            spinner.style.display = 'inline-block';
        } else {
            spinner.style.display = 'none';
        }
    }
}

async function stopGenAll() {
    if (!_batchGenAllActive) return;
    
    if (!confirm('确定要停止批量生成吗？')) return;
    
    try {
        await fetch('/api/generate/batch-all/stop', {method: 'POST'});
        _batchGenAllActive = false;
        updateProgress('已停止', 0);
        toast('已停止批量生成', 'info');
        
        setTimeout(() => {
            document.getElementById('batchProgressArea').style.display = 'none';
            document.getElementById('btnBatchGenAll').disabled = false;
            document.getElementById('btnStopGen').disabled = true;
        }, 1000);
    } catch (e) {
        toast('停止失败: ' + e.message, 'error');
    }
}

async function genContent() {
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先创建或选择一个项目', 'warning'); return; }
    const ch = getCurrentChapter();
    if (!ch) { toast('请先选择一个章节', 'warning'); return; }
    if (ch.outlineStatus !== 'confirmed') { toast('请先确认本章大纲', 'warning'); return; }

    const btn = document.getElementById('btnGenContent');
    btn.disabled = true;
    btn.innerHTML = '⏳ 生成中...';

    try {
        const prompt = buildPrompt(true);
        const resp = await api('POST', '/api/generate/content', {
            novel_id: state.currentNovelId,
            chapter_id: state.currentChapterId,
            prompt: prompt,
            temperature: parseFloat(document.getElementById('tempShow').textContent),
            top_p: parseFloat(document.getElementById('toppShow').textContent),
            max_tokens: 16384
        });

        const text = cleanGemmaOutput(resp.data.generated);
        document.getElementById('chContent').value = text;

        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`, {
            content: text,
            contentStatus: 'done'
        });

        ch.content = text;
        ch.contentStatus = 'done';
        ch.wordCount = text.length;

        updateBtnStates(ch);
        renderChapterList();
        toast('内容生成完成', 'success');
    } catch (e) {
        toast('生成失败: ' + e.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = '📄 生成内容';
    }
}

async function regenContent() {
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    const ch = getCurrentChapter();
    if (!ch) { toast('请先选择章节', 'warning'); return; }

    const btn = document.getElementById('btnRegen');
    btn.disabled = true;
    btn.innerHTML = '⏳ 重新生成...';

    try {
        const existingContent = ch.content || "";
        const req = ch.requirement?.trim();
        let prompt;
        if (existingContent && req) {
            prompt = buildPrompt(true) + `\\n\\n【现有正文】（请根据上述创作要求对以下内容进行修改）：\\n${existingContent.substring(0, 2000)}`;
        } else if (existingContent) {
            prompt = buildPrompt(true) + `\\n\\n【现有正文】（请在保留原意的基础上重新整理优化）：\\n${existingContent.substring(0, 2000)}`;
        } else {
            prompt = buildPrompt(true);
        }
        const resp = await api('POST', '/api/generate/content', {
            novel_id: state.currentNovelId,
            chapter_id: state.currentChapterId,
            prompt: prompt,
            temperature: parseFloat(document.getElementById('tempShow').textContent),
            top_p: parseFloat(document.getElementById('toppShow').textContent),
            max_tokens: 16384
        });

        const text = cleanGemmaOutput(resp.data.generated);
        document.getElementById('chContent').value = text;

        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${state.currentChapterId}`, {
            content: text,
            contentStatus: 'done'
        });

        ch.content = text;
        ch.contentStatus = 'done';
        ch.wordCount = text.length;

        updateBtnStates(ch);
        toast('重新生成完成', 'success');
    } catch (e) {
        toast('重新生成失败: ' + e.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = '🔄 重新生成';
    }
}

// ==================== 批量生成所有内容 ====================

async function startGenAllContent() {
    if (!state.modelConnected) { toast('请先连接模型服务', 'warning'); return; }
    if (!state.currentNovelId) { toast('请先选择项目', 'warning'); return; }
    
    const force = document.getElementById('forceGenAll').checked;
    const confirmMsg = force
        ? '⚠️ 将强制重新生成所有章节的大纲和内容！\n原有内容将被覆盖！\n确定要继续吗？'
        : '确定要一键生成所有章节内容吗？（已有正文的章节将被跳过）';
    if (!confirm(confirmMsg)) {
        return;
    }
    
    const projectId = state.currentNovelId;
    const targetWordCount = parseInt(document.getElementById('chWordCount').value) || 3000;
    const sectionWordCount = parseInt(document.getElementById('sectionWordCount').value) || 1500;
    
    document.getElementById('btnGenAllContent').disabled = true;
    document.getElementById('btnStopGenAll').disabled = false;
    
    try {
        const resp = await fetch('/api/generate/batch-all/start', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({projectId, targetWordCount, sectionWordCount, force})
        });
        const data = await resp.json();
        
        if (data.error) {
            toast('启动失败: ' + data.message, 'error');
            document.getElementById('btnGenAllContent').disabled = false;
            document.getElementById('btnStopGenAll').disabled = true;
            return;
        }
        
        toast('批量生成已启动，请等待完成...', 'info');
        
        const chapterList = document.getElementById('chapterList');
        if (chapterList) {
            chapterList.style.pointerEvents = 'none';
            chapterList.style.opacity = '0.6';
        }
        
    } catch (e) {
        toast('启动失败: ' + e.message, 'error');
        document.getElementById('btnGenAllContent').disabled = false;
        document.getElementById('btnStopGenAll').disabled = true;
    }
}

async function genNextChapterContent() {
    if (state.shouldStopGenAll) {
        // 用户请求停止，不再生成下一章
        finishGenAllContent('已停止，下一章的生成被取消');
        return;
    }
    
    if (state.currentGenAllChapterIndex >= state.genAllChapterQueue.length) {
        // 所有章节都已生成
        finishGenAllContent('全部章节生成完成！');
        return;
    }
    
    const chapterId = state.genAllChapterQueue[state.currentGenAllChapterIndex];
    const chapterOrder = state.currentGenAllChapterIndex + 1;
    const totalChapters = state.genAllChapterQueue.length;
    
    toast(`正在生成第${chapterOrder}/${totalChapters}章...`, 'info');
    
    // 切换到对应章节
    await selectChapter(chapterId);
    
    // 等待一小段时间让UI更新
    await new Promise(resolve => setTimeout(resolve, 500));
    
    // 获取当前章节
    const ch = getCurrentChapter();
    if (!ch) {
        // 跳过无法获取的章节
        state.currentGenAllChapterIndex++;
        await genNextChapterContent();
        return;
    }
    
    try {
        // 构建提示词（使用捕获的参数，防止生成过程中用户修改）
        const prompt = buildPrompt(true);
        const params = state.capturedGenParams || {
            temperature: parseFloat(document.getElementById('tempShow').textContent),
            top_p: parseFloat(document.getElementById('toppShow').textContent)
        };
        
        // 调用API生成
        const resp = await api('POST', '/api/generate/content', {
            novel_id: state.currentNovelId,
            chapter_id: chapterId,
            prompt: prompt,
            temperature: params.temperature,
            top_p: params.top_p,
            max_tokens: 16384
        });
        
        const text = cleanGemmaOutput(resp.data.generated);
        
        // 保存内容
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${chapterId}`, {
            content: text,
            contentStatus: 'done'
        });
        
        // 更新本地状态
        ch.content = text;
        ch.contentStatus = 'done';
        ch.wordCount = text.length;
        
        // 更新章节列表显示
        renderChapterList();
        
        // 完成后继续下一章
        state.currentGenAllChapterIndex++;
        await genNextChapterContent();
        
    } catch (e) {
        toast(`第${chapterOrder}章生成失败: ${e.message}`, 'error');
        // 生成失败也继续下一章
        state.currentGenAllChapterIndex++;
        await genNextChapterContent();
    }
}

async function stopGenAllContent() {
    if (!state.isGeneratingAll) return;
    
    try {
        // 调用后端停止API
        await fetch('/api/generate/batch-all/stop', {method: 'POST'});
        state.shouldStopGenAll = true;
        state.isGeneratingAll = false;
        toast('已发出停止指令', 'warning');
        document.getElementById('btnStopGenAll').disabled = true;
    } catch (e) {
        toast('停止失败: ' + e.message, 'error');
    }
}

function finishGenAllContent(message) {
    state.isGeneratingAll = false;
    state.shouldStopGenAll = false;
    state.genAllChapterQueue = [];
    state.currentGenAllChapterIndex = 0;
    delete state.capturedGenParams;
    
    // 恢复按钮状态
    document.getElementById('btnGenAllContent').disabled = false;
    document.getElementById('btnStopGenAll').disabled = true;
    
    // 恢复章节列表点击
    const chapterList = document.getElementById('chapterList');
    if (chapterList) {
        chapterList.style.pointerEvents = 'auto';
        chapterList.style.opacity = '1';
    }
    
    toast(message, 'success');
}

function parseAndFillOutline(text) {
    const result = { title: '', outline: '' };
    const clean = text
        .replace(/\r\n/g, '\n')
        .replace(/^thought[\s:：].*$/gim, '')
        .replace(/^#+\s*/gm, '')
        .replace(/\*\*/g, '')
        .replace(/\*/g, '');

    const blocks = clean.split(/\n{2,}/).filter(b => b.trim().length > 2);

    // 跳过模板标签
    const isSkip = (line) => {
        const skip = ['章节标题', '章节大纲', '标题：', '标题:', '小说标题', '第1章', '第2章', '第3章', '章节', '---', '====', '**'];
        return skip.some(s => line.includes(s));
    };

    let foundTitle = null;
    for (const block of blocks) {
        const firstLine = block.split('\n')[0].trim();
        if (firstLine.match(/^---+$/)) continue;
        if (firstLine.startsWith('-') || firstLine.startsWith('*')) continue;
        if (isSkip(firstLine)) continue;

        if (!foundTitle && firstLine.length > 1 && firstLine.length < 40) {
            const cleaned = firstLine.replace(/^[\d一二三四五六七八九十]+[、.。：:]/, '').trim();
            if (cleaned) { foundTitle = cleaned; break; }
        }
    }
    if (!foundTitle) {
        for (const block of blocks) {
            const firstLine = block.split('\n')[0].trim();
            if (firstLine.length > 2 && firstLine.length < 35 && !firstLine.startsWith('-') && !isSkip(firstLine)) {
                foundTitle = firstLine; break;
            }
        }
    }
    result.title = foundTitle || '';

    const outlineBlocks = [];
    for (const block of blocks) {
        const firstLine = block.split('\n')[0].trim();
        if (firstLine === result.title) continue;
        if (firstLine.match(/^---+$/)) continue;
        if (isSkip(firstLine)) continue;
        if (block.trim().length > 0) outlineBlocks.push(block.trim());
    }
    result.outline = outlineBlocks.join('\n\n').substring(0, 2000);

    return result;
}
function cleanGemmaOutput(text) {
    let cleaned = text;
    cleaned = cleaned.replace(/<\|channel>[^\n]*/g, '');
    cleaned = cleaned.replace(/^<channel\|>([\s\S]*?)(?=\n|$)/gm, '\$1');
    cleaned = cleaned.replace(/[\u0e00-\u0e7f]/g, '');
    cleaned = cleaned.replace(/[\u1800-\u18af]/g, '');
    const lines = cleaned.split('\n');
    const resultLines = [];
    for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        if (/^[\-\*=#\s]+$/.test(trimmed)) continue;
        if (/^[\-]{5,}.*?[\-]{5,}/.test(trimmed)) continue;
        if (trimmed.length < 3 && /[^\u4e00-\u9fa5A-Za-z0-9]/.test(trimmed)) continue;
        resultLines.push(line);
    }
    return resultLines.join('\n').trim();
}
function detectService() {
    const serviceType = document.getElementById('cfgServiceType').value;
    const host = document.getElementById('cfgHost').value.trim();
    const port = document.getElementById('cfgPort').value.trim();

    // 云端API不需要检测
    if (serviceType === 'minimax' || serviceType === 'openai') {
        document.getElementById('connInfo').textContent = `${serviceType} 云端API`;
        toast('云端API无需检测，可直接连接', 'info');
        return;
    }

    if (!host || !port) {
        toast('请输入服务地址和端口', 'warning');
        return;
    }

    state.currentService = {
        type: serviceType,
        host: host,
        port: parseInt(port)
    };

    toast('正在检测服务...', '');
    // 通过 Flask 后端代理检测，解决浏览器 CORS 跨域问题
    api('POST', '/api/connect', {
        host: host,
        port: parseInt(port),
        model: '',
        serviceType: serviceType
    }).then(data => {
        const models = data.data?.models || [];
        if (models.length > 0) {
            state.currentService.models = models;
            const connInfo = document.getElementById('connInfo');
            connInfo.textContent = `${data.data?.type || serviceType} 在线 | 模型：${models.slice(0, 3).join('、')}${models.length > 3 ? '...' : ''}`;

            // 模型名来自服务端,不能直接拼进 innerHTML
            const modelSelect = document.getElementById('cfgModel');
            modelSelect.innerHTML = '';
            models.forEach(m => {
                const opt = document.createElement('option');
                opt.value = m;
                opt.textContent = m;
                modelSelect.appendChild(opt);
            });
            toast(`检测到 ${models.length} 个模型`, 'success');
        } else {
            document.getElementById('connInfo').textContent = '未检测到模型';
            toast('未检测到模型', 'warning');
        }
    }).catch(err => {
        document.getElementById('connInfo').textContent = '服务连接失败';
        toast('服务连接失败，请检查地址', 'error');
        state.currentService = null;
    });
}

async function connectModel() {
    // 新的模型连接函数 - 已被testModelConnection替代
    await testModelConnection();
}

// 小说设置面板模型类型变更时显示/隐藏相关字段
function onModelTypeChange() {
    const modelType = document.getElementById('nsModelType').value;
    const apiEndpointField = document.getElementById('nsApiEndpointField');
    const apiKeyField = document.getElementById('nsApiKeyField');
    
    if (modelType === 'ollama') {
        apiEndpointField.style.display = 'block';
        apiKeyField.style.display = 'none';
        document.getElementById('nsApiEndpoint').placeholder = '如：http://localhost:11434、https://api.openai.com/v1';
    } else if (modelType === 'minimax') {
        apiEndpointField.style.display = 'block';
        apiKeyField.style.display = 'block';
        document.getElementById('nsApiEndpoint').value = 'https://api.minimaxi.com/anthropic/v1';
        document.getElementById('nsApiEndpoint').placeholder = 'https://api.minimaxi.com/anthropic/v1';
    } else if (modelType === 'openai') {
        apiEndpointField.style.display = 'block';
        apiKeyField.style.display = 'block';
        document.getElementById('nsApiEndpoint').placeholder = 'https://api.openai.com/v1';
    } else if (modelType === 'lmstudio') {
        apiEndpointField.style.display = 'block';
        apiKeyField.style.display = 'none';
        document.getElementById('nsApiEndpoint').placeholder = '如：http://localhost:1234';
    }
}

// 右边栏服务类型变更时显示/隐藏相关字段
function onRightPanelModelTypeChange() {
    const modelType = document.getElementById('cfgServiceType').value;
    const apiEndpointField = document.getElementById('cfgApiEndpointField');
    const apiKeyField = document.getElementById('cfgApiKeyField');
    const hostField = document.getElementById('cfgHost');
    const portField = document.getElementById('cfgPort');
    
    if (modelType === 'ollama') {
        apiEndpointField.style.display = 'none';
        apiKeyField.style.display = 'none';
        hostField.parentElement.style.display = 'block';
        portField.parentElement.style.display = 'block';
        hostField.placeholder = '如：192.168.1.100';
    } else if (modelType === 'minimax') {
        apiEndpointField.style.display = 'block';
        apiKeyField.style.display = 'block';
        hostField.parentElement.style.display = 'none';
        portField.parentElement.style.display = 'none';
        document.getElementById('cfgApiEndpoint').value = 'https://api.minimaxi.com/anthropic/v1';
    } else if (modelType === 'openai') {
        apiEndpointField.style.display = 'block';
        apiKeyField.style.display = 'block';
        hostField.parentElement.style.display = 'none';
        portField.parentElement.style.display = 'none';
        document.getElementById('cfgApiEndpoint').placeholder = 'https://api.openai.com/v1';
    } else if (modelType === 'lmstudio') {
        apiEndpointField.style.display = 'none';
        apiKeyField.style.display = 'none';
        hostField.parentElement.style.display = 'block';
        portField.parentElement.style.display = 'block';
        hostField.placeholder = '如：localhost';
    }
}

// 测试模型连接
async function testModelConnection() {
    const modelType = document.getElementById('nsModelType').value;
    const apiEndpoint = document.getElementById('nsApiEndpoint').value.trim();
    const apiKey = document.getElementById('nsApiKey').value.trim();
    const modelName = document.getElementById('nsModelName').value.trim();
    
    document.getElementById('nsModelStatus').textContent = '测试中...';
    
    try {
        let endpoint, port, host;
        
        if (modelType === 'ollama' || modelType === 'lmstudio') {
            const url = new URL(apiEndpoint);
            host = url.hostname;
            port = url.port || (modelType === 'ollama' ? '11434' : '1234');
            endpoint = apiEndpoint;
        } else {
            endpoint = apiEndpoint;
            host = 'cloud';
            port = 443;
        }
        
        const resp = await api('POST', '/api/connect', {
            host: host,
            port: parseInt(port),
            model: modelName,
            apiKey: apiKey,
            endpoint: endpoint,
            serviceType: modelType
        });
        
        document.getElementById('nsModelStatus').textContent = '✅ 连接成功';
        document.getElementById('nsModelStatus').style.color = '#22c55e';
        state.modelConnected = true;
        state.currentService = { type: modelType, host, port, model: modelName };
        updateStatusIndicator();
        toast('连接成功！', 'success');
    } catch (e) {
        document.getElementById('nsModelStatus').textContent = '❌ 连接失败';
        document.getElementById('nsModelStatus').style.color = '#dc2626';
        toast('连接失败: ' + e.message, 'error');
    }
}

async function connectModel() {
    const serviceType = document.getElementById('cfgServiceType').value;
    const host = document.getElementById('cfgHost').value.trim();
    const port = document.getElementById('cfgPort').value.trim();
    const apiEndpoint = document.getElementById('cfgApiEndpoint').value.trim();
    const apiKey = document.getElementById('cfgApiKey').value.trim();
    const modelSelect = document.getElementById('cfgModel');
    const model = modelSelect?.value;

    // 云端API不需要host/port
    if (serviceType !== 'minimax' && serviceType !== 'openai') {
        if (!host || !port) {
            toast('请填写服务地址和端口', 'warning');
            return;
        }
    }

    try {
        let endpoint = apiEndpoint;
        let finalHost = host;
        let finalPort = port ? parseInt(port) : 0;

        if (serviceType === 'minimax' || serviceType === 'openai') {
            finalHost = 'cloud';
            finalPort = 443;
            if (!apiKey) {
                toast('请填写 API Key', 'warning');
                return;
            }
        }

        await api('POST', '/api/connect', {
            host: finalHost,
            port: finalPort,
            model: model,
            apiKey: apiKey,
            endpoint: endpoint,
            serviceType: serviceType
        });

        state.currentService = { type: serviceType, host, port: finalPort, model, apiKey, endpoint };
        state.modelConnected = true;
        updateStatusIndicator();
        document.getElementById('connInfo').textContent = `${serviceType} ✅ 已连接`;
        toast('已连接', 'success');
    } catch (e) {
        toast('连接失败: ' + e.message, 'error');
    }
}

function updateStatusIndicator() {
    const dot = document.getElementById('statusDot');
    const text = document.getElementById('statusText');
    if (state.modelConnected && state.currentService) {
        dot.className = 'status-dot';
        text.textContent = `${state.currentService.type} @ ${state.currentService.host}:${state.currentService.port}`;
    } else {
        dot.className = 'status-dot offline';
        text.textContent = '未连接';
    }
}
// ==================== 小说设置 ====================
function showNovelSettings() {
    const n = state.novels[state.currentNovelId];
    if (!n) { toast('请先选择或创建一个项目', 'warning'); return; }

    document.getElementById('nsTitle').value = n.title || '';
    document.getElementById('nsTotalWords').value = n.totalWords || '';
    document.getElementById('nsPerChapterWords').value = n.perChapterWords || '';
    document.getElementById('nsTargetChapters').value = n.targetChapters || 5;
    document.getElementById('nsWorld').value = n.world || '';
    document.getElementById('nsStyle').value = n.style || '';
    document.getElementById('nsPlot').value = n.plot || '';
    document.getElementById('nsChars').value = n.chars || '';
    document.getElementById('nsItems').value = n.items || '';
    document.getElementById('nsOrdItems').value = n.ordinary_items || '';

    calcTotalWords();
    renderOutlineTable();

    document.getElementById('tabsBar').style.display = 'none';
    document.getElementById('chapterActionBar').style.display = 'none';
    hideAllViews();
    document.getElementById('viewNovelSettings').classList.remove('editor--hidden');
}

function hideNovelSettings() {
    document.getElementById('tabsBar').style.display = 'flex';
    document.getElementById('chapterActionBar').style.display = 'flex';
    hideAllViews();
    // 直接恢复tab状态，不调用switchTab避免选中第一章
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('tab--active'));
    document.querySelector(`.tab[data-tab="${state.currentTab}"]`).classList.add('tab--active');
    document.getElementById('tabOutline').classList.toggle('editor--hidden', state.currentTab !== 'outline');
    document.getElementById('tabContent').classList.toggle('editor--hidden', state.currentTab !== 'content');
    document.getElementById('tabExport').classList.toggle('editor--hidden', state.currentTab !== 'export');
}

function hideAllViews() {
    document.getElementById('tabOutline').classList.add('editor--hidden');
    document.getElementById('tabContent').classList.add('editor--hidden');
    document.getElementById('tabExport').classList.add('editor--hidden');
    document.getElementById('viewNovelSettings').classList.add('editor--hidden');
    
}

// 追踪最近修改的字数字段
let _lastWordFieldModified = null;
let _wordFieldClearTimer = null;

function onWordFieldFocus(field) {
    _lastWordFieldModified = field;
    if (_wordFieldClearTimer) clearTimeout(_wordFieldClearTimer);
    _wordFieldClearTimer = setTimeout(() => {
        _lastWordFieldModified = null;
    }, 1000);
}

// 字数同步辅助函数：当小说设置的总字数变化时，同步到各章节
// 用户填了字数的章节保持不变，没填的章节设为平均值
async function syncChaptersWordCountFromTotal(totalWords, perChapterWords, targetChapters) {
    const n = state.novels[state.currentNovelId];
    if (!n || !n.chapters) return;

    const chapters = Object.values(n.chapters).sort((a, b) => a.order - b.order);
    
    // 计算平均值（如果perChapterWords有值就用它，否则用totalWords/targetChapters）
    let avgWordCount = perChapterWords;
    if (!avgWordCount && totalWords && targetChapters) {
        avgWordCount = Math.round(totalWords / targetChapters);
    }

    // 统计已填字数的章节和未填的
    const filledChapters = chapters.filter(ch => ch.wordCount && ch.wordCount > 0);
    const emptyChapters = chapters.filter(ch => !ch.wordCount || ch.wordCount <= 0);

    if (emptyChapters.length === 0) {
        // 所有章节都有字数，不需要同步
        return;
    }

    // 如果有平均值，给未填的章节填上
    if (avgWordCount && avgWordCount > 0) {
        const updates = [];
        for (const ch of emptyChapters) {
            updates.push(
                api('PUT', `/api/projects/${state.currentNovelId}/chapters/${ch.id}`, {
                    wordCount: avgWordCount
                }).then(() => {
                    ch.wordCount = avgWordCount;
                }).catch(err => {
                    console.error(`同步章节${ch.id}字数失败:`, err);
                })
            );
        }
        await Promise.allSettled(updates);
    }
}

// 当大纲表格中的章节字数变化时，同步更新小说设置
async function syncNovelSettingsFromChapter(chapterId, newWordCount) {
    const n = state.novels[state.currentNovelId];
    if (!n) return;

    // 立即用当前章节的新字数更新 state
    const ch = n.chapters[chapterId];
    if (ch) {
        ch.wordCount = newWordCount && newWordCount > 0 ? newWordCount : 0;
    }

    // 用所有已填字数的章节实时计算总和
    const chapters = Object.values(n.chapters);
    const filledChapters = chapters.filter(c => c.wordCount && c.wordCount > 0);

    if (filledChapters.length === 0) return; // 没有章节填了字数，什么都不做

    const sum = filledChapters.reduce((acc, c) => acc + c.wordCount, 0);
    const avg = Math.round(sum / filledChapters.length);

    // 更新小说设置显示
    document.getElementById('nsTotalWords').value = sum;
    document.getElementById('nsPerChapterWords').value = avg;

    // 保存到服务器
    await api('PUT', `/api/projects/${state.currentNovelId}`, {
        totalWords: sum,
        perChapterWords: avg
    });

    n.totalWords = sum;
    n.perChapterWords = avg;
}


function calcTotalWords() {
    const total = parseInt(document.getElementById('nsTotalWords').value) || null;
    const per = parseInt(document.getElementById('nsPerChapterWords').value) || null;
    const chapters = parseInt(document.getElementById('nsTargetChapters').value) || 1;

    const totalHint = document.getElementById('nsTotalHint');
    const perHint = document.getElementById('nsPerChapterHint');

    totalHint.innerHTML = '';
    perHint.textContent = '';

    // "以用户修改的为最高优先级"：用户修改的字段不变，其他自动计算
    if (_lastWordFieldModified === 'total') {
        if (per && chapters) {
            const calc = per * chapters;
            totalHint.textContent = `即 ${calc.toLocaleString()} 字（共${chapters}章）`;
        } else if (total && chapters && !per) {
            const avg = Math.round(total / chapters);
            perHint.textContent = `平均每章 ${avg.toLocaleString()} 字`;
        }
    } else if (_lastWordFieldModified === 'per') {
        if (total && chapters) {
            const calc = Math.round(total / chapters);
            perHint.textContent = `平均每章 ${calc.toLocaleString()} 字`;
        }
        if (per && chapters) {
            const calc = per * chapters;
            totalHint.textContent = `即 ${calc.toLocaleString()} 字（共${chapters}章）`;
        }
    } else if (_lastWordFieldModified === 'chapters') {
        if (total && per) {
            const calc = Math.round(total / per);
            totalHint.textContent = `即 ${total.toLocaleString()} 字（共${chapters}章，每章约${calc.toLocaleString()}字）`;
        } else if (per && chapters) {
            const calc = per * chapters;
            totalHint.textContent = `即 ${calc.toLocaleString()} 字（共${chapters}章）`;
        }
    } else {
        if (per && chapters && !total) {
            const calc = per * chapters;
            totalHint.textContent = `即 ${calc.toLocaleString()} 字（共${chapters}章）`;
        } else if (total && chapters && !per) {
            const avg = Math.round(total / chapters);
            perHint.textContent = `平均每章 ${avg.toLocaleString()} 字`;
        }
    }
}

function calcChapterWordCount() {
    const chWord = parseInt(document.getElementById('chWordCount').value) || null;
    const secWord = parseInt(document.getElementById('sectionWordCount').value) || null;
    const hint = document.getElementById('chWordCountHint');

    if (!hint) return;

    if (_lastWordFieldModified === 'ch') {
        if (chWord && secWord && secWord > 0) {
            const calc = Math.ceil(chWord / secWord);
            hint.textContent = `约 ${calc} 节`;
        }
    } else if (_lastWordFieldModified === 'sec') {
        if (chWord && secWord && secWord > 0) {
            const calc = Math.ceil(chWord / secWord);
            hint.textContent = `约 ${calc} 节`;
        }
    } else {
        if (chWord && secWord && secWord > 0) {
            const calc = Math.ceil(chWord / secWord);
            hint.textContent = `约 ${calc} 节`;
        } else {
            hint.textContent = '';
        }
    }
}

function renderOutlineTable() {
    const n = state.novels[state.currentNovelId];
    if (!n || !n.chapters) return;
    const tbody = document.getElementById('outlineTableBody');
    tbody.innerHTML = '';
    const defaultPerChapter = getPerChapterTarget();

    Object.values(n.chapters).sort((a, b) => a.order - b.order).forEach(ch => {
        const statusLabel = { pending: '未确认', editing: '编辑中', confirmed: '已确认' }[ch.outlineStatus];
        const tr = document.createElement('tr');

        const numTd = document.createElement('td');
        numTd.className = 'outline-table__num';
        numTd.textContent = ch.order;

        const titleTd = document.createElement('td');
        titleTd.className = 'outline-table__title';
        const titleInput = document.createElement('input');
        titleInput.type = 'text';
        titleInput.value = ch.title || '';
        titleInput.addEventListener('change', () => updateOutlineTable(ch.id, 'title', titleInput.value));
        titleTd.appendChild(titleInput);

        const wordsTd = document.createElement('td');
        wordsTd.className = 'outline-table__words';
        const wordsInput = document.createElement('input');
        wordsInput.type = 'number';
        wordsInput.value = ch.wordCount || '';
        wordsInput.placeholder = defaultPerChapter || '—';
        wordsInput.title = '不填则使用默认值';
        wordsInput.addEventListener('change', () =>
            updateOutlineTable(ch.id, 'wordCount', wordsInput.value ? parseInt(wordsInput.value) : null));
        wordsTd.appendChild(wordsInput);

        const synTd = document.createElement('td');
        synTd.className = 'outline-table__synopsis';
        const synTextarea = document.createElement('textarea');
        synTextarea.value = ch.outline || ch.synopsis || '';
        synTextarea.addEventListener('change', () => updateOutlineTable(ch.id, 'outline', synTextarea.value));
        synTd.appendChild(synTextarea);

        const statusTd = document.createElement('td');
        statusTd.className = 'outline-table__status';
        const statusTag = document.createElement('span');
        statusTag.className = `status-tag status-tag--${ch.outlineStatus || 'pending'}`;
        statusTag.textContent = statusLabel || '';
        statusTd.appendChild(statusTag);

        const actionTd = document.createElement('td');
        actionTd.className = 'outline-table__action';

        const toggleBtn = document.createElement('button');
        toggleBtn.className = ch.outlineStatus === 'confirmed' ? 'btn-secondary' : 'btn-success';
        toggleBtn.style.padding = '3px 8px';
        toggleBtn.style.fontSize = '10px';
        toggleBtn.textContent = ch.outlineStatus === 'confirmed' ? '取消确认' : '确认';
        toggleBtn.addEventListener('click', () => {
            if (ch.outlineStatus === 'confirmed') {
                outlineTableUnconfirm(ch.id);
            } else {
                outlineTableConfirm(ch.id);
            }
        });

        const editBtn = document.createElement('button');
        editBtn.className = 'btn-secondary';
        editBtn.style.padding = '3px 8px';
        editBtn.style.fontSize = '10px';
        editBtn.textContent = '编辑';
        editBtn.addEventListener('click', () => outlineTableGoChapter(ch.id));

        actionTd.appendChild(toggleBtn);
        actionTd.appendChild(editBtn);

        tr.appendChild(numTd);
        tr.appendChild(titleTd);
        tr.appendChild(wordsTd);
        tr.appendChild(synTd);
        tr.appendChild(statusTd);
        tr.appendChild(actionTd);
        tbody.appendChild(tr);
    });
}

async function outlineTableConfirm(id) {
    try {
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${id}`, {
            outlineStatus: 'confirmed'
        });
        const ch = state.novels[state.currentNovelId].chapters[id];
        if (ch) ch.outlineStatus = 'confirmed';
        renderOutlineTable();
        toast('大纲已确认', 'success');
    } catch (e) {
        toast('操作失败: ' + e.message, 'error');
    }
}

async function outlineTableUnconfirm(id) {
    try {
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${id}`, {
            outlineStatus: 'editing'
        });
        const ch = state.novels[state.currentNovelId].chapters[id];
        if (ch) ch.outlineStatus = 'editing';
        renderOutlineTable();
        toast('已取消确认', 'success');
    } catch (e) {
        toast('操作失败: ' + e.message, 'error');
    }
}

async function updateOutlineTable(id, field, value) {
    try {
        const payload = { [field]: value };
        // outline 变化时同步更新 synopsis（兼容旧字段）
        if (field === 'outline') {
            payload['synopsis'] = value;
        }
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${id}`, payload);
        const ch = state.novels[state.currentNovelId].chapters[id];
        if (ch) {
            ch[field] = value;
            if (field === 'outline') ch['synopsis'] = value;
        }
        if (field === 'title') renderChapterList();
        
        // 如果修改了字数，同步更新小说设置
        if (field === 'wordCount') {
            await syncNovelSettingsFromChapter(id, value);
        }
    } catch (e) {
        toast('更新失败: ' + e.message, 'error');
    }
}

function outlineTableGoChapter(id) {
    hideNovelSettings();
    selectChapter(id);
}

async function saveNovelSettings() {
    const novelId = state.currentNovelId;
    if (!novelId) { toast('请先选择项目', 'warning'); return; }

    const title = document.getElementById('nsTitle').value;
    const totalWords = parseInt(document.getElementById('nsTotalWords').value) || null;
    const perChapterWords = parseInt(document.getElementById('nsPerChapterWords').value) || null;
    const targetChapters = parseInt(document.getElementById('nsTargetChapters').value) || 5;
    const world = document.getElementById('nsWorld').value;
    const style = document.getElementById('nsStyle').value;
    const plot = document.getElementById('nsPlot').value;
    const chars = document.getElementById('nsChars').value;

    try {
        // 保存到服务器
        const resp = await api('PUT', `/api/projects/${novelId}`, {
            title, totalWords, perChapterWords, targetChapters, world, style, plot, chars,
            items: document.getElementById('nsItems').value,
            ordinary_items: document.getElementById('nsOrdItems').value
        });

        // 立即更新本地缓存
        const updatedNovel = resp.data;
        state.novels[novelId] = updatedNovel;

        // 如果totalWords或perChapterWords变了，同步到各章节（用户填了的不变，没填的补上）
        if (totalWords !== null || perChapterWords !== null) {
            await syncChaptersWordCountFromTotal(totalWords, perChapterWords, targetChapters);
        }

        // 更新显示
        updateNovelCard(updatedNovel);
        toast('小说设置已保存', 'success');
        hideNovelSettings();
    } catch (e) {
        toast('保存失败: ' + e.message, 'error');
    }
}

// ==================== 导出 ====================
async function doExport() {
    const n = state.novels[state.currentNovelId];
    if (!n) return;

    const filename = document.getElementById('exportFilename').value.trim() || n.title;
    const format = document.getElementById('exportFormat').value;
    const includeOutline = document.getElementById('exportIncludeOutline').checked;
    const includeTitle = document.getElementById('exportIncludeTitle').checked;
    const range = document.getElementById('exportRange').value;

    let chapters = Object.values(n.chapters).sort((a, b) => a.order - b.order);
    // hasContent：章节级或sections级有内容即可，不管状态
    const hasContent = (ch) => {
        if (ch.content) return true;
        if (ch.sections) return Object.values(ch.sections).some(s => s.content);
        return false;
    };
    if (range === 'done') chapters = chapters.filter(c => hasContent(c));
    if (chapters.length === 0) { toast('没有可导出的内容', 'warning'); return; }

    let text = '';
    if (format === 'md') {
        text += `# ${n.title}\n\n`;
        if (n.style) text += `## 风格/基调\n${n.style}\n\n`;
        if (n.world) text += `## 世界观\n${n.world}\n\n`;
        if (n.plot) text += `## 主线\n${n.plot}\n\n`;
        if (n.chars) text += `## 人物\n${n.chars}\n\n`;
        text += `---\n\n`;
    }

    chapters.forEach(ch => {
        if (includeTitle) text += `${format === 'md' ? '## ' : ''}第${ch.order}章 ${ch.title}\n\n`;
        if (includeOutline && ch.synopsis) text += `【简介】${ch.synopsis}\n\n`;
        if (includeOutline && ch.plot) text += `【大纲】${ch.plot}\n\n`;
        
        // 如果章节有sections，合并所有节的内容
        if (ch.sections) {
            const sections = Object.values(ch.sections).sort((a, b) => a.order - b.order);
            sections.forEach(sec => {
                if (sec.content) {
                    text += sec.content;
                    text += '\n\n';
                }
            });
        } else if (ch.content) {
            text += ch.content;
            text += '\n\n';
        }
    });

    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${filename}.${format === 'md' ? 'md' : 'txt'}`;
    a.click();
    URL.revokeObjectURL(url);
    toast('导出成功', 'success');
}

function previewExport() {
    const n = state.novels[state.currentNovelId];
    if (!n) return;
    const range = document.getElementById('exportRange').value;
    let chapters = Object.values(n.chapters).sort((a, b) => a.order - b.order);
    
    // 检查章节是否有内容（章节级或sections级），不管状态是什么
    const hasContent = (ch) => {
        if (ch.content) return true;
        if (ch.sections) {
            return Object.values(ch.sections).some(s => s.content);
        }
        return false;
    };
    
    if (range === 'done') chapters = chapters.filter(c => hasContent(c));
    if (chapters.length === 0) { toast('没有可预览的内容', 'warning'); return; }

    const preview = chapters.map(ch => `[第${ch.order}章] ${ch.title}`).join('\n');
    document.getElementById('exportPreview').style.display = 'block';
    document.getElementById('exportPreviewContent').textContent = preview.substring(0, 500) +
        (preview.length > 500 ? '\n...' : '');
}

// ==================== 弹窗 ====================
let pendingConfirmCb = null;
function showModal(id) {
    const el = document.getElementById(id);
    el.classList.remove('modal-bg--hidden');
    el.classList.remove('hidden');
}
function hideModal(id) {
    const el = document.getElementById(id);
    el.classList.add('modal-bg--hidden');
    el.classList.add('hidden');
}
function showConfirm(msg, cb) {
    document.getElementById('confirmMsg').textContent = msg;
    pendingConfirmCb = cb;
    showModal('confirmModal');
}
function doConfirm() {
    hideModal('confirmModal');
    if (pendingConfirmCb) pendingConfirmCb();
}

// ==================== 右键菜单 ====================
let ctxChapterId = null;
function showCtx(e, id) {
    e.preventDefault();
    ctxChapterId = id;
    const m = document.getElementById('ctxMenu');
    m.style.left = e.pageX + 'px';
    m.style.top = e.pageY + 'px';
    m.classList.add('ctx-menu--show');
}
document.addEventListener('click', () => document.getElementById('ctxMenu').classList.remove('ctx-menu--show'));

function ctxGenOutline() { selectChapter(ctxChapterId); setTimeout(() => genOutline(), 100); }
function ctxRegenOutline() {
    selectChapter(ctxChapterId);
    setTimeout(async () => {
        const ch = state.novels[state.currentNovelId].chapters[ctxChapterId];
        ch.outlineStatus = 'pending';
        ch.synopsis = ''; ch.plot = ''; ch.characters = ''; ch.goal = '';
        renderChapterList();
        selectChapter(ctxChapterId);
        await genOutline();
    }, 100);
}
async function ctxConfirm() {
    const ch = state.novels[state.currentNovelId].chapters[ctxChapterId];
    if (ch.outlineStatus !== 'confirmed') {
        await api('PUT', `/api/projects/${state.currentNovelId}/chapters/${ctxChapterId}`, { outlineStatus: 'confirmed' });
        ch.outlineStatus = 'confirmed';
        renderChapterList();
        selectChapter(ctxChapterId);
        toast('大纲已确认', 'success');
    }
}
function ctxGenContent() { selectChapter(ctxChapterId); setTimeout(() => genContent(), 100); }
function ctxRegen() { selectChapter(ctxChapterId); setTimeout(() => regenContent(), 100); }

async function ctxMoveUp() {
    const ch = state.novels[state.currentNovelId].chapters[ctxChapterId];
    if (ch.order <= 1) return;
    // 简单实现：交换顺序号
    const prev = Object.values(state.novels[state.currentNovelId].chapters).find(c => c.order === ch.order - 1);
    if (prev) {
        [ch.order, prev.order] = [prev.order, ch.order];
        renderChapterList();
    }
}
async function ctxMoveDown() {
    const ch = state.novels[state.currentNovelId].chapters[ctxChapterId];
    const next = Object.values(state.novels[state.currentNovelId].chapters).find(c => c.order === ch.order + 1);
    if (next) {
        [ch.order, next.order] = [next.order, ch.order];
        renderChapterList();
    }
}
async function ctxDelete() {
    const ch = state.novels[state.currentNovelId].chapters[ctxChapterId];
    showConfirm(`确定删除「${ch.title}」吗？此操作不可恢复。`, async () => {
        try {
            await api('DELETE', `/api/projects/${state.currentNovelId}/chapters/${ctxChapterId}`);
            delete state.novels[state.currentNovelId].chapters[ctxChapterId];
            state.currentChapterId = Object.keys(state.novels[state.currentNovelId].chapters)[0] || null;
            renderChapterList();
            if (state.currentChapterId) await selectChapter(state.currentChapterId);
            else clearChapterEditor();
            toast('章节已删除', 'success');
        } catch (e) {
            toast('删除失败: ' + e.message, 'error');
        }
    });
}

// ==================== 工具函数 ====================
function getCurrentChapter() {
    const n = state.novels[state.currentNovelId];
    return n?.chapters?.[state.currentChapterId];
}

function toast(msg, type = '') {
    const t = document.getElementById('toast');
    // 提示语可能带上服务端的错误信息,转义后再拼 HTML 片段
    t.innerHTML = escapeHtml(msg) + (type === 'error' ? '<span style="margin-left:12px;opacity:0.7">[点击关闭]</span>' : '');
    t.className = 'toast' + (type ? ' toast--' + type : '');
    t.onclick = () => t.classList.remove('toast--show'); // error可点击关闭
    setTimeout(() => t.classList.add('toast--show'), 10);
    if (type !== 'error') {
        setTimeout(() => t.classList.remove('toast--show'), 2500);
    }
}

// 监听导出范围变化
document.getElementById('exportRange').addEventListener('change', () => {
    const n = state.novels[state.currentNovelId];
    if (!n) return;
    const done = Object.values(n.chapters || {}).filter(c => c.contentStatus === 'done').length;
    document.getElementById('exportRangeHint').textContent = `（${done}章节已完成）`;
});

// 启动
init();

// 窗口大小变化时自动调整正文 textarea 高度
function resizeTextareas() {
    const ta = document.getElementById('chContent');
    if (!ta) return;
    const rect = ta.getBoundingClientRect();
    const windowH = window.innerHeight;
    const fromTop = rect.top;
    ta.style.height = Math.max(400, windowH - fromTop - 24) + 'px';
}

// 监听窗口大小变化
window.addEventListener('resize', resizeTextareas);

// 内容 tab 显示时也调整一次
const _origSwitchTab = switchTab;
window.switchTab = function(el) {
    _origSwitchTab.apply(this, arguments);
    if (state && state.currentTab === 'content') {
        setTimeout(resizeTextareas, 50);
    }
    if (state && state.currentTab === 'outline') {
        setTimeout(autoResizeChapterRequirement, 50);
    }
};

// 全局设置 textarea 自动调整大小
function autoResizeTextarea(textarea) {
    if (!textarea) return;
    textarea.style.height = 'auto';
    var minH = parseInt(textarea.getAttribute('data-min-height')) || 110;
    textarea.style.height = Math.max(minH, textarea.scrollHeight) + 'px';
}

function autoResizeGlobalTextareas() {
    ['nsWorld', 'nsStyle', 'nsPlot', 'nsChars'].forEach(function(id) {
        var ta = document.getElementById(id);
        if (ta) autoResizeTextarea(ta);
    });
}

// 章节要求 textarea 自动调整
function autoResizeChapterRequirement() {
    var ta = document.getElementById('chRequirement');
    if (ta) autoResizeTextarea(ta);
}

// 为全局设置 textarea 绑定输入事件
document.addEventListener('DOMContentLoaded', function() {
    ['nsWorld', 'nsStyle', 'nsPlot', 'nsChars'].forEach(function(id) {
        var ta = document.getElementById(id);
        if (ta) {
            ta.setAttribute('data-min-height', '110');
            ta.addEventListener('input', function() { autoResizeTextarea(this); });
            autoResizeTextarea(ta); // 初始调整
        }
    });
    // 章节要求 textarea
    var chReq = document.getElementById('chRequirement');
    if (chReq) {
        chReq.setAttribute('data-min-height', '60');
        chReq.addEventListener('input', function() { autoResizeTextarea(this); });
        autoResizeTextarea(chReq);
    }
});

// showNovelSettings 时调整一次
var _origShowNovelSettings = showNovelSettings;
window.showNovelSettings = function() {
    _origShowNovelSettings.apply(this, arguments);
    setTimeout(autoResizeGlobalTextareas, 50);
};
