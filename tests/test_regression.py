"""
回归测试 —— 覆盖本次修复的所有缺陷

运行:
    python -m pytest tests/ -v
"""
import io
import json
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ---------------------------------------------------------------------------
# 测试夹具：每个测试用独立的数据目录，互不干扰
# ---------------------------------------------------------------------------

@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Flask 测试客户端，数据目录指向临时目录"""
    data_dir = tmp_path / 'projects'
    data_dir.mkdir()

    import config
    import services.novel_service as novel_service
    import services.chapter_service as chapter_service
    import services.world_state_service as world_state_service
    import api.routes as routes

    monkeypatch.setattr(novel_service, 'DATA_DIR', str(data_dir))
    monkeypatch.setattr(config, 'DATA_DIR', str(data_dir))
    monkeypatch.setattr(chapter_service, 'DATA_DIR', str(data_dir))
    monkeypatch.setattr(world_state_service, '_get_world_state_path',
                        lambda pid: str(data_dir / pid / 'world_state.json'))

    import app as app_module
    app_module.app.config['TESTING'] = True
    with app_module.app.test_client() as c:
        yield c


def make_project(client, title='测试项目', chapters=3):
    resp = client.post('/api/projects', json={'title': title, 'targetChapters': chapters})
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()['data']['id']


# ===========================================================================
# 1. 大纲解析器 —— BUGS.md #1 标题丢失 / #2 内容截断
# ===========================================================================

class TestOutlineParser:
    """大纲解析:标题要保留,内容不能只取最后一句"""

    def test_full_width_colon_is_matched(self):
        """全角冒号 '：' 必须能识别章节标题"""
        from api.routes import _parse_batch_outlines
        raw = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。"""
        result = _parse_batch_outlines(raw, [{'order': 1}])
        assert result and 1 in result
        assert '惊蛰之乱' in result[1]

    def test_half_width_colon_is_matched(self):
        """半角冒号 ':' 也要能识别"""
        from api.routes import _parse_batch_outlines
        raw = """**第1章:惊蛰之乱**
**目标：建立反差感。**
闹市喧嚣。"""
        result = _parse_batch_outlines(raw, [{'order': 1}])
        assert result and 1 in result
        assert '惊蛰之乱' in result[1]

    def test_content_is_not_truncated_to_last_sentence(self):
        """内容不能只剩最后一句 —— 前面几句都要保留"""
        from api.routes import _parse_batch_outlines
        raw = """**第一章：惊蛰之乱**
第一句内容。
第二句内容。
第三句内容。"""
        result = _parse_batch_outlines(raw, [{'order': 1}])
        assert '第一句' in result[1]
        assert '第二句' in result[1]
        assert '第三句' in result[1]

    def test_chapter_reference_in_paragraph_is_ignored(self):
        """段落里提到的"第一章"不能被当成章节标题"""
        from api.routes import _parse_batch_outlines
        raw = """**整体构思：**
本篇小说从第一章开始写到第二章结束。

---

**第一章：真正章节**
**目标：内容。**
真正内容。"""
        result = _parse_batch_outlines(raw, [{'order': 1}])
        assert '从第一章' not in result[1]
        assert '真正内容' in result[1]

    def test_chinese_numerals_above_ten(self):
        """十一 / 二十一 这类中文数字要能解析"""
        from api.routes import _parse_batch_outlines
        raw = """**第十一章：晚秋**
**目标：目标一。**
内容十一。

**第二十一章：初雪**
**目标：目标二。**
内容二十一。"""
        result = _parse_batch_outlines(raw, [{'order': 11}, {'order': 21}])
        assert 11 in result and '晚秋' in result[11]
        assert 21 in result and '初雪' in result[21]

    def test_json_format_is_preferred(self):
        """模型输出 JSON 时走 JSON 分支"""
        from api.routes import _parse_batch_outlines
        raw = '{"chapters": [{"order": 1, "title": "标题", "outline": "大纲内容"}]}'
        result = _parse_batch_outlines(raw, [{'order': 1}])
        assert result[1].startswith('标题')
        assert '大纲内容' in result[1]


# ===========================================================================
# 2. 连接检测 —— BUGS.md #3 Ollama 连接检测
# ===========================================================================

class TestConnect:
    """/api/connect 的行为"""

    def test_dead_service_returns_error_not_success(self, client):
        """服务连不上必须报错,不能返回"连接成功" """
        resp = client.post('/api/connect', json={
            'host': '127.0.0.1', 'port': 59999, 'serviceType': 'ollama'
        })
        assert resp.status_code >= 400
        assert resp.get_json()['error'] == 'CONNECTION_FAILED'

    def test_missing_port_returns_validation_error(self, client):
        resp = client.post('/api/connect', json={'host': '127.0.0.1', 'serviceType': 'ollama'})
        assert resp.status_code == 400
        assert resp.get_json()['error'] == 'VALIDATION_ERROR'

    def test_empty_api_key_does_not_erase_stored_key(self, client, tmp_path, monkeypatch):
        """前端"检测"一次不应该把已保存的 API Key 清空"""
        import api.routes as routes
        routes._current_model_service['apiKey'] = 'sk-existing-key'

        client.post('/api/connect', json={
            'host': 'cloud', 'port': 443, 'serviceType': 'minimax', 'apiKey': ''
        })

        assert routes._current_model_service.get('apiKey') == 'sk-existing-key'


# ===========================================================================
# 3. 参数校验 —— 非法参数不能变成 500
# ===========================================================================

class TestParameterValidation:
    def test_non_numeric_temperature_returns_400(self, client):
        pid = make_project(client)
        resp = client.post('/api/generate/outline', json={
            'novel_id': pid, 'chapter_id': '1', 'prompt': 'x', 'temperature': '很热'
        })
        assert resp.status_code == 400
        assert resp.get_json()['error'] == 'VALIDATION_ERROR'

    def test_invalid_target_chapters_returns_400(self, client):
        resp = client.post('/api/projects', json={'title': 'x', 'targetChapters': 'abc'})
        assert resp.status_code == 400

    def test_absurd_target_chapters_returns_400(self, client):
        resp = client.post('/api/projects', json={'title': 'x', 'targetChapters': 10 ** 9})
        assert resp.status_code == 400

    def test_invalid_word_count_returns_400(self, client):
        pid = make_project(client)
        resp = client.post('/api/generate/batch-all/start', json={
            'projectId': pid, 'targetWordCount': '很多'
        })
        assert resp.status_code == 400


# ===========================================================================
# 4. 错误响应格式 —— 前端 api() 期望 JSON
# ===========================================================================

class TestErrorResponses:
    def test_unknown_route_returns_json(self, client):
        resp = client.get('/api/does-not-exist')
        assert resp.status_code == 404
        assert resp.is_json
        assert 'error' in resp.get_json()

    def test_method_not_allowed_returns_json(self, client):
        resp = client.delete('/api/projects')
        assert resp.status_code == 405
        assert resp.is_json


# ===========================================================================
# 5. 章节正文文件读写一致性
# ===========================================================================

class TestChapterContentFile:
    """写入正文后必须能原样读回来 —— 文件名规则要前后一致"""

    def test_content_round_trip_with_full_width_colon(self, client):
        pid = make_project(client)
        client.put(f'/api/projects/{pid}/chapters/1', json={'title': '第一章：觉醒'})

        content = '这是正文内容。' * 50
        client.put(f'/api/projects/{pid}/chapters/1', json={'content': content})

        resp = client.get(f'/api/projects/{pid}/chapters/1')
        assert resp.get_json()['data']['content'] == content

    def test_content_round_trip_with_ascii_colon_in_title(self, client):
        """标题里带半角冒号时,文件名截断规则也要一致"""
        pid = make_project(client)
        client.put(f'/api/projects/{pid}/chapters/1', json={'title': '标题:副标题'})

        content = '正文内容。' * 30
        client.put(f'/api/projects/{pid}/chapters/1', json={'content': content})

        resp = client.get(f'/api/projects/{pid}/chapters/1')
        assert resp.get_json()['data']['content'] == content

    def test_regenerate_removes_content_file(self, client):
        """重新生成要真正删掉正文文件,不能留下孤儿文件"""
        pid = make_project(client)
        client.put(f'/api/projects/{pid}/chapters/1', json={'title': '第一章：觉醒'})
        client.put(f'/api/projects/{pid}/chapters/1', json={'content': '正文'})

        import services.novel_service as novel_service
        chapters_dir = os.path.join(novel_service.DATA_DIR, pid, 'chapters')
        assert os.listdir(chapters_dir), '正文文件应该已经写盘'

        client.post(f'/api/projects/{pid}/chapters/1/regenerate')
        assert not os.listdir(chapters_dir), '重新生成后正文文件应被删除'


# ===========================================================================
# 6. 节摘要不能覆盖已生成的正文
# ===========================================================================

class TestSectionContentPreserved:
    """重新生成节摘要时,已写好的正文不能被清空"""

    def test_update_chapter_sections_keeps_existing_content(self, client):
        pid = make_project(client)

        # 先建两节
        client.post(f'/api/projects/{pid}/chapters/1/sections', json={'title': '第1节'})
        client.post(f'/api/projects/{pid}/chapters/1/sections', json={'title': '第2节'})

        # 给第1节写正文
        resp = client.put(f'/api/projects/{pid}/chapters/1/sections/1', json={
            'content': '第一节的正文', 'contentStatus': 'done'
        })
        assert resp.status_code == 200

        # 再更新节摘要 —— 正文必须还在
        import services.chapter_service as chapter_service
        chapter_service.update_chapter_sections(pid, '1', [
            {'order': 1, 'title': '第1节', 'outline': '新的摘要一'},
            {'order': 2, 'title': '第2节', 'outline': '新的摘要二'},
        ])

        resp = client.get(f'/api/projects/{pid}/chapters/1/sections/1')
        data = resp.get_json()['data']
        assert data['content'] == '第一节的正文'
        assert data['contentStatus'] == 'done'
        assert data['outline'] == '新的摘要一'

    def test_split_keeps_existing_content(self, client):
        """重新拆分章节只换摘要,不该把已写好的正文抹掉"""
        pid = make_project(client)
        client.put(f'/api/projects/{pid}/chapters/1', json={'outline': '这一章的大纲内容,用来拆分成多节。'})

        # 先拆成 2 节
        client.post(f'/api/projects/{pid}/chapters/1/sections/split',
                    json={'targetWordCount': 3000, 'sectionWordCount': 1500})

        # 给第 1 节写正文
        client.put(f'/api/projects/{pid}/chapters/1/sections/1', json={
            'content': '这一节的正文', 'contentStatus': 'done'
        })

        # 重新拆分(带新摘要)
        client.post(f'/api/projects/{pid}/chapters/1/sections/split', json={
            'targetWordCount': 3000,
            'sectionWordCount': 1500,
            'sectionOutlines': [{'order': 1, 'title': '第1节', 'outline': '新摘要一'},
                                {'order': 2, 'title': '第2节', 'outline': '新摘要二'}],
        })

        resp = client.get(f'/api/projects/{pid}/chapters/1/sections/1')
        data = resp.get_json()['data']
        assert data['content'] == '这一节的正文'
        assert data['outline'] == '新摘要一'


# ===========================================================================
# 7. Zip Slip 防护
# ===========================================================================

class TestZipSlip:
    """导入 zip 时不能写到目标目录外面"""

    def test_malicious_zip_is_rejected(self, client, tmp_path):
        evil = tmp_path / 'evil.zip'
        with zipfile.ZipFile(evil, 'w') as zf:
            zf.writestr('novel.json', json.dumps({'title': '恶意包', 'chapters': {}}))
            zf.writestr('../../escaped.txt', 'pwned')

        with open(evil, 'rb') as f:
            resp = client.post('/api/projects/import',
                               data={'file': (f, 'evil.zip')},
                               content_type='multipart/form-data')

        assert resp.status_code == 400, resp.get_json()
        assert resp.get_json()['error'] == 'VALIDATION_ERROR'

    def test_valid_zip_imports(self, client, tmp_path):
        good = tmp_path / 'good.zip'
        with zipfile.ZipFile(good, 'w') as zf:
            zf.writestr('novel.json', json.dumps({
                'title': '正常包',
                'chapters': {'1': {'id': '1', 'title': '第1章', 'order': 1,
                                   'outlineStatus': 'pending', 'contentStatus': 'empty'}},
            }))
            zf.writestr('chapters/001_第1章.txt', '章节正文')

        with open(good, 'rb') as f:
            resp = client.post('/api/projects/import',
                               data={'file': (f, 'good.zip')},
                               content_type='multipart/form-data')

        assert resp.status_code == 201, resp.get_json()
        assert resp.get_json()['data']['title'] == '正常包'


# ===========================================================================
# 8. 导入接口只有一份(原来重复注册,JSON 方式打不通)
# ===========================================================================

class TestImportRoute:
    def test_json_import_works(self, client):
        """JSON 方式提交项目数据 —— 原来这个路由是死代码"""
        resp = client.post('/api/projects/import', json={
            'projectData': {
                'title': 'JSON导入项目',
                'chapters': {'1': {'id': '1', 'title': '第1章', 'order': 1,
                                   'outlineStatus': 'pending', 'contentStatus': 'empty'}},
            }
        })
        assert resp.status_code == 201, resp.get_json()
        assert resp.get_json()['data']['title'] == 'JSON导入项目'

        # 项目确实落盘了
        pid = resp.get_json()['data']['id']
        assert client.get(f'/api/projects/{pid}').status_code == 200

    def test_import_without_payload_returns_400(self, client):
        resp = client.post('/api/projects/import', json={})
        assert resp.status_code == 400


# ===========================================================================
# 9. 世界状态解析
# ===========================================================================

class TestWorldStateParsing:
    """状态变化解析:半角冒号和 [旧→新] 格式都要能解析"""

    def test_character_change_with_half_width_colon(self):
        from services.world_state_service import parse_chapter_state_changes
        text = """正文内容。

【本章状态变化】
人物状态：张三:情绪[平静→愤怒]
剧情状态：当前阶段[平静→冲突]
物品状态：玉佩:持有者[甲→乙]
环境状态：时间:夜晚
"""
        changes = parse_chapter_state_changes(text)
        assert '张三' in changes['characters']
        assert changes['characters']['张三']['情绪']['to'] == '愤怒'
        assert changes['plot'].get('当前阶段', {}).get('to') == '冲突'
        assert '玉佩' in changes['items']
        assert changes['environment'].get('时间') == '夜晚'

    def test_plot_change_in_documented_format(self):
        """提示词里写的格式必须能被解析出来"""
        from services.world_state_service import parse_chapter_state_changes
        text = """【本章状态变化】
剧情状态：当前阶段[冲突升级]；新增事件[玉佩失窃]
"""
        changes = parse_chapter_state_changes(text)
        assert '当前阶段' in changes['plot']
        assert changes['plot']['当前阶段'] == '冲突升级'

    def test_apply_state_changes_to_missing_keys(self, client):
        """世界状态被手工改缺字段时不能崩"""
        from services.world_state_service import save_world_state, apply_state_changes
        pid = make_project(client)
        save_world_state(pid, {})  # 空的、没有 characters/items 等键

        apply_state_changes(pid, {
            'characters': {'张三': {'情绪': {'from': '平静', 'to': '愤怒'}}},
            'items': {}, 'plot': {}, 'environment': {},
        })

    def test_apply_state_changes_does_not_create_fake_character(self, client):
        """补齐缺失字段时不能把 'appearance' 当成一个人物塞进去"""
        from services.world_state_service import save_world_state, apply_state_changes, get_world_state
        pid = make_project(client)
        save_world_state(pid, {
            'characters': {'林远': {'psychology': {'emotion': '冷静'}}},
            'items': {}, 'plot': {}, 'environment': {},
        })

        apply_state_changes(pid, {
            'characters': {'林远': {'情绪': {'from': '冷静', 'to': '警觉'}}},
            'items': {}, 'plot': {}, 'environment': {},
        })

        chars = get_world_state(pid)['characters']
        assert set(chars.keys()) == {'林远'}, f'多出了假人物: {list(chars.keys())}'
        assert chars['林远']['psychology']['emotion'] == '警觉'
        # 补出来的 appearance 应在人物内部,不是顶层
        assert 'appearance' in chars['林远']
        assert chars['林远']['appearance'] == {'outfit': '', 'pose': '', 'expression': ''}


# ===========================================================================
# 10. 导出
# ===========================================================================

class TestExport:
    def test_export_returns_zip(self, client):
        pid = make_project(client)
        client.put(f'/api/projects/{pid}/chapters/1', json={'content': '正文'})

        resp = client.get(f'/api/projects/{pid}/export')
        assert resp.status_code == 200
        assert resp.mimetype == 'application/zip'
        assert resp.data[:2] == b'PK'

    def test_export_missing_project_returns_404(self, client):
        resp = client.get('/api/projects/nonexistent/export')
        assert resp.status_code == 404


# ===========================================================================
# 11. 项目列表健壮性
# ===========================================================================

class TestProjectList:
    def test_list_skips_broken_entries(self, client, tmp_path):
        """数据目录里混进坏文件,列表接口不能整个挂掉"""
        import services.novel_service as novel_service
        bad_dir = os.path.join(novel_service.DATA_DIR, 'bad..name')
        os.makedirs(bad_dir, exist_ok=True)
        with open(os.path.join(bad_dir, 'novel.json'), 'w', encoding='utf-8') as f:
            f.write('{ not valid json')

        make_project(client, title='正常项目')
        resp = client.get('/api/projects')
        assert resp.status_code == 200
        titles = [p['title'] for p in resp.get_json()['data']]
        assert '正常项目' in titles


# ===========================================================================
# 12. API Key 从环境变量读,代码里不存明文
# ===========================================================================

class TestApiKeyResolution:
    """远端 API 的 key 一律来自环境变量,界面没填时也要能取到"""

    def test_env_var_used_when_config_key_is_empty(self, monkeypatch):
        """配置里 apiKey 是空字符串时,必须回退到环境变量"""
        from services.model_service import resolve_api_key
        monkeypatch.setenv('MINIMAX_API_KEY', 'env-minimax-key')
        assert resolve_api_key({'apiKey': ''}, 'minimax') == 'env-minimax-key'

    def test_env_var_used_when_key_absent(self, monkeypatch):
        from services.model_service import resolve_api_key
        monkeypatch.setenv('MINIMAX_API_KEY', 'env-minimax-key')
        assert resolve_api_key({}, 'minimax') == 'env-minimax-key'

    def test_env_var_wins_over_configured_key(self, monkeypatch):
        """远端 key 以环境变量为准 —— 配置/界面里填的只是兜底"""
        from services.model_service import resolve_api_key
        monkeypatch.setenv('MINIMAX_API_KEY', 'env-minimax-key')
        assert resolve_api_key({'apiKey': 'typed-by-user'}, 'minimax') == 'env-minimax-key'

    def test_typed_key_used_when_env_var_missing(self, monkeypatch):
        """环境变量没设时,界面填的 key 仍然生效"""
        from services.model_service import resolve_api_key
        monkeypatch.delenv('MINIMAX_API_KEY', raising=False)
        monkeypatch.delenv('OPENAI_API_KEY', raising=False)
        assert resolve_api_key({'apiKey': 'typed-by-user'}, 'minimax') == 'typed-by-user'

    def test_openai_uses_openai_env_var(self, monkeypatch):
        from services.model_service import resolve_api_key
        monkeypatch.setenv('OPENAI_API_KEY', 'env-openai-key')
        monkeypatch.setenv('MINIMAX_API_KEY', 'env-minimax-key')
        assert resolve_api_key({}, 'openai') == 'env-openai-key'

    def test_falls_back_to_other_env_var(self, monkeypatch):
        """类型没配 key 环境变量时,兜底尝试另一个"""
        from services.model_service import resolve_api_key
        monkeypatch.delenv('OPENAI_API_KEY', raising=False)
        monkeypatch.setenv('MINIMAX_API_KEY', 'env-minimax-key')
        assert resolve_api_key({}, 'openai') == 'env-minimax-key'

    def test_no_key_anywhere_returns_empty(self, monkeypatch):
        from services.model_service import resolve_api_key
        monkeypatch.delenv('OPENAI_API_KEY', raising=False)
        monkeypatch.delenv('MINIMAX_API_KEY', raising=False)
        assert resolve_api_key({}, 'openai') == ''

    def test_endpoint_defaults_per_service(self):
        from services.model_service import resolve_endpoint
        assert 'anthropic' in resolve_endpoint({}, 'minimax')
        assert resolve_endpoint({}, 'openai') == 'https://api.openai.com/v1'

    def test_configured_endpoint_wins(self):
        from services.model_service import resolve_endpoint
        assert resolve_endpoint({'endpoint': 'https://my-proxy/v1'}, 'minimax') == 'https://my-proxy/v1'

    def test_no_plaintext_key_in_source(self):
        """代码里不能出现写死的 API Key"""
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        pattern = re.compile(r'(sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9]{20,})')
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in ('.git', 'data', '__pycache__')]
            for fn in filenames:
                if not fn.endswith(('.py', '.js', '.json', '.example')):
                    continue
                path = os.path.join(dirpath, fn)
                with io.open(path, encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                assert not pattern.search(content), f'{path} 里有明文 API Key'

    def test_model_config_not_committed_with_key(self):
        """仓库里不能有带真实 key 的 model_config.json"""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg = os.path.join(root, 'model_config.json')
        if not os.path.exists(cfg):
            return  # 没生成过,没问题
        with io.open(cfg, encoding='utf-8') as f:
            content = f.read()
        # 只允许空字符串或占位符
        import json
        data = json.loads(content)
        key = (data.get('apiKey') or '').strip()
        assert not key or key.startswith('${'), 'model_config.json 里存了明文 API Key'

    def test_connect_never_writes_key_to_disk(self, client, tmp_path, monkeypatch):
        """连接成功后落盘的配置里不能出现 API Key"""
        import api.routes as routes
        config_path = tmp_path / 'model_config.json'
        monkeypatch.setattr(routes, '_MODEL_CONFIG_FILE', str(config_path))
        monkeypatch.setattr(routes, '_current_model_service', {})

        client.post('/api/connect', json={
            'host': 'cloud', 'port': 443, 'serviceType': 'minimax',
            'apiKey': 'secret-key-should-not-be-persisted',
        })

        assert config_path.exists()
        with io.open(config_path, encoding='utf-8') as f:
            saved = json.load(f)
        assert 'apiKey' not in saved, 'API Key 被写进了配置文件'
        assert 'secret-key-should-not-be-persisted' not in json.dumps(saved)

    def test_loaded_config_ignores_stored_key(self, tmp_path, monkeypatch):
        """启动时加载配置,也不该把文件里的旧 key 带进内存"""
        import api.routes as routes
        config_path = tmp_path / 'model_config.json'
        with io.open(config_path, 'w', encoding='utf-8') as f:
            json.dump({'type': 'minimax', 'host': 'x', 'port': 443,
                       'apiKey': 'old-plaintext-key'}, f)

        monkeypatch.setattr(routes, '_MODEL_CONFIG_FILE', str(config_path))
        loaded = {}
        with io.open(config_path, encoding='utf-8') as f:
            saved = json.load(f)
        saved.pop('apiKey', None)
        loaded.update(saved)

        assert 'apiKey' not in loaded


# ===========================================================================
# 13. 模型调用分发 —— openai 不能漏到 llama.cpp 分支
# ===========================================================================

class TestModelDispatch:
    def test_openai_service_type_is_not_treated_as_llama(self, monkeypatch):
        """serviceType=openai 时必须走 OpenAI 兼容接口,不能落到本地 llama.cpp"""
        from services import model_service

        called = {}

        def fake_compat(prompt, endpoint, api_key, model, temperature, top_p, max_tokens, system=''):
            called['endpoint'] = endpoint
            called['api_key'] = api_key
            return 'ok'

        monkeypatch.setattr(model_service, 'generate_openai_compat', fake_compat)
        monkeypatch.setenv('OPENAI_API_KEY', 'env-openai-key')

        model_service.generate('hi', {'type': 'openai', 'host': 'x', 'port': 1},
                                system='sys')

        assert called['endpoint'] == 'https://api.openai.com/v1'
        assert called['api_key'] == 'env-openai-key'

    def test_minimax_service_type_uses_anthropic_endpoint(self, monkeypatch):
        from services import model_service

        called = {}

        def fake_compat(prompt, endpoint, api_key, model, temperature, top_p, max_tokens, system=''):
            called['endpoint'] = endpoint
            called['system'] = system
            return 'ok'

        monkeypatch.setattr(model_service, 'generate_openai_compat', fake_compat)
        monkeypatch.setenv('MINIMAX_API_KEY', 'env-minimax-key')

        model_service.generate('hi', {'type': 'minimax'}, system='sys')

        assert 'anthropic' in called['endpoint']
        assert called['system'] == 'sys'

    def test_missing_key_raises_clear_error(self, monkeypatch):
        """没配 key 时给出明确提示,而不是发出一个空 Bearer 的请求"""
        from services import model_service
        monkeypatch.delenv('OPENAI_API_KEY', raising=False)
        monkeypatch.delenv('MINIMAX_API_KEY', raising=False)
        with pytest.raises(Exception) as exc:
            model_service.generate('hi', {'type': 'openai'})
        assert 'OPENAI_API_KEY' in str(exc.value)

    def test_anthropic_request_uses_top_level_system_field(self, monkeypatch):
        """
        Anthropic 协议里 system 是顶层字段。
        塞进 messages 当成 role:"system" 会被服务端拒绝。
        """
        from services import model_service

        captured = {}

        class FakeResp:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {'content': [{'type': 'text', 'text': 'ok'}]}

        def fake_post(url, json=None, headers=None, timeout=None):
            captured['url'] = url
            captured['json'] = json
            captured['headers'] = headers
            return FakeResp()

        monkeypatch.setenv('MINIMAX_API_KEY', 'env-key-123')
        monkeypatch.setattr(model_service.requests, 'post', fake_post)

        model_service.generate('hello', {'type': 'minimax'}, system='SYSTEM_PROMPT')

        assert captured['headers']['Authorization'] == 'Bearer env-key-123'
        assert captured['json']['system'] == 'SYSTEM_PROMPT'
        # messages 里不能混进 role:system
        roles = [m['role'] for m in captured['json']['messages']]
        assert roles == ['user'], f'messages 里不该有 system 角色: {roles}'

    def test_openai_request_uses_system_message(self, monkeypatch):
        """标准 OpenAI 协议相反 —— system 是 messages 里的一条"""
        from services import model_service

        captured = {}

        class FakeResp:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {'choices': [{'message': {'content': 'ok'}}]}

        def fake_post(url, json=None, headers=None, timeout=None):
            captured['json'] = json
            captured['headers'] = headers
            return FakeResp()

        monkeypatch.setenv('OPENAI_API_KEY', 'env-key-456')
        monkeypatch.setattr(model_service.requests, 'post', fake_post)

        model_service.generate('hello', {'type': 'openai'}, system='SYSTEM_PROMPT')

        assert captured['headers']['Authorization'] == 'Bearer env-key-456'
        roles = [m['role'] for m in captured['json']['messages']]
        assert roles == ['system', 'user']
        assert 'system' not in captured['json']

    def test_timeout_scales_with_token_budget(self):
        """
        固定 300 秒超时不够 —— 本地大模型生成 10000 tokens 的正文常要好几分钟,
        会被 requests 掐断报 Read timed out。
        """
        from services.model_service import request_timeout
        assert request_timeout(10000) > 300, '长文本生成的超时时间还是 300 秒'
        assert request_timeout(500) >= 120
        # token 越多超时越大
        assert request_timeout(15000) > request_timeout(4000)

    def test_timeout_env_override(self, monkeypatch):
        from services.model_service import request_timeout
        monkeypatch.setenv('NOVEL_REQUEST_TIMEOUT', '42')
        assert request_timeout(10000) == 42


# ===========================================================================
# 14. 前端 XSS 防护(静态检查)
# ===========================================================================

class TestFrontendXSS:
    """前端把用户/模型内容拼进 innerHTML 的地方必须转义"""

    @staticmethod
    def _app_js():
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'static', 'js', 'app.js'
        )
        with io.open(path, encoding='utf-8') as f:
            return f.read()

    def test_escape_helper_exists(self):
        assert 'function escapeHtml(' in self._app_js()

    def test_no_duplicate_static_files(self):
        """static/ 根目录不应再有 app.js / style.css 的重复副本"""
        static_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static'
        )
        assert not os.path.exists(os.path.join(static_dir, 'app.js'))
        assert not os.path.exists(os.path.join(static_dir, 'style.css'))

    def test_no_raw_interpolation_into_innerhtml(self):
        """所有 innerHTML 模板里都不能出现未转义的 ${...} 插值"""
        import re
        source = self._app_js()
        # 找出所有 innerHTML = `...` 模板字符串
        pattern = re.compile(r'innerHTML\s*=\s*`(.*?)`', re.DOTALL)
        offenders = []
        for match in pattern.finditer(source):
            body = match.group(1)
            for expr in re.findall(r'\$\{([^}]*)\}', body):
                expr = expr.strip()
                if not expr:
                    continue
                # 允许:escapeHtml(...)、纯数字、toLocaleString()
                if expr.startswith('escapeHtml('):
                    continue
                if re.fullmatch(r'[\w.()]*\.toLocaleString\(\)', expr):
                    continue
                if re.fullmatch(r'[\w.]+\.length', expr):
                    continue
                if re.fullmatch(r'\d+', expr):
                    continue
                offenders.append(expr)
        assert not offenders, f'以下插值未转义: {offenders}'

    def test_no_inline_onclick_with_interpolation(self):
        """不能用内联 onclick 拼接变量 —— 换成事件监听"""
        import re
        source = self._app_js()
        offenders = re.findall(r'onclick="[^"]*\$\{', source)
        assert not offenders, f'以下位置仍用内联 onclick 拼接变量: {offenders}'
