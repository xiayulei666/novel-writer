# 缺陷跟踪列表

> 最后更新：2026-11-06（修复版）
> 本文档记录**修复版**目录 `写小说-修复/` 的缺陷状态。

---

## 📋 概览

- 修复前：解析器 12 个测试 **11 个失败**（解析器基本完全不可用）
- 修复后：`tests/` 共 **87 个测试全部通过**（1 个 Web UI 测试因缺 playwright 跳过）
- 本次共修复 **36 个缺陷**，覆盖功能缺失、数据丢失、安全漏洞三类
- 已接真实模型（`192.168.1.100:1324` 本地 llama.cpp）跑通端到端全流程

---

## 🔴 已修复 — 功能类

| # | 问题 | 根因 | 修复位置 |
|---|------|------|----------|
| 1 | **批量生成大纲标题丢失** | 正则用 `[::]` 只匹配半角冒号，中文模型输出的是全角 `：`，章节标题行**一个都匹配不到** | `api/routes.py` `_CHAPTER_HEADER_RE` |
| 2 | **内容被截断（只取最后一句）** | 提取逻辑只取 `paragraphs[-1]`，且"目标"正则写成了 `\\s*`（raw string 里是字面量反斜杠+s），永远匹配不到 | `api/routes.py` `_clean_chapter_body()` |
| 3 | **重新生成节摘要会清空已写好的正文** | `update_chapter_sections()` 整体重建 sections，正文被重置为 `""` | `services/chapter_service.py` |
| 4 | **Ollama 连接检测失败却提示"连接成功"** | `detect_service()` 失败返回 `None`，路由却当成功返回；LM Studio / textgen-webui 根本不探测 | `api/routes.py` `connect_model()` + `services/model_service.py` |
| 5 | **"检测"一次就清空已保存的 API Key** | `apiKey` 默认 `""` 也被写回配置 | `api/routes.py` `connect_model()` |
| 6 | **JSON 方式导入项目打不通** | 同一路径 `/projects/import` 注册了两次，Werkzeug 只匹配先注册的那个，JSON 分支是死代码 | `api/routes.py` 合并为一个接口 |
| 7 | **停止批量生成后仍提示"生成完成"** | `BatchGenerateStoppedException` 被外层 `except Exception` 吞掉 | `services/chapter_service.py` |
| 8 | **章节正文文件删不掉** | `regenerate_chapter` 用 `ch['title']` 生成文件名，而读写用的是 `_safe_chapter_title`，两者不一致 | `services/chapter_service.py` |
| 9 | **剧情状态变化永远解析不出来** | 提示词里的格式是 `当前阶段[变化]`，解析器只认 `键：值` | `services/world_state_service.py` |
| 10 | **人物状态半角冒号解析失败** | `if '：' not in line and '：' not in line` —— 同一个字符写了两遍 | `services/world_state_service.py` |
| 11 | **批量生成进度显示错误** | `completed_ch` 在回调里被局部变量遮蔽，外层变量从未更新 | `api/routes.py` |
| 12 | **拆分结果显示"4 节"实际是字典键数** | `len(split_result)` 用在了 dict 上 | `services/chapter_service.py` |
| 13 | **`NOVEL_DATA_DIR` 环境变量不生效** | `config.py` 里写死了路径 | `config.py` / `services/novel_service.py` |

---

## 🔴 已修复 — 数据丢失类

| # | 问题 | 说明 |
|---|------|------|
| 14 | **导入项目丢章节正文文件** | zip 里的 `chapters/*.txt` 没被复制到新项目 |
| 15 | **章节正文写进去读不出来** | 标题含半角冒号时，写入和读取用了不同的文件名规则 |
| 16 | **世界状态被手工编辑缺字段后崩溃** | `apply_state_changes` 直接下标访问 `state['characters']` |
| 17 | **`plot`/`chars` 为 null 时补充接口 500** | `plot[:600]` 对 None 切片 |

---

## 🔴 已修复 — 安全类

| # | 问题 | 说明 |
|---|------|------|
| 18 | **Zip Slip 任意文件写入** | `zf.extractall(temp_dir)` 未校验成员路径，恶意 zip 的 `../../xxx` 能写到目录外 |
| 19 | **存储型 XSS（项目标题）** | 标题直接拼进 `innerHTML` + 内联 `onclick` |
| 20 | **存储型 XSS（章节标题 / 大纲）** | 章节标题、大纲、节标题、节摘要全部直接拼进 `innerHTML` |
| 21 | **存储型 XSS（大纲总览表）** | 标题拼进 `value="..."` 属性、摘要拼进 `<textarea>` |
| 22 | **模型名 XSS** | 服务端返回的模型名直接拼进 `<option value="">` |
| 23 | **章节数无上限** | `targetChapters` 可以传 10 亿，一次请求把磁盘写满 |
| 24 | **路径穿越** | 项目 ID 校验不完整（空值、非字符串未拦截） |

---

## 🟡 已修复 — 健壮性类

| # | 问题 | 说明 |
|---|------|------|
| 25 | **服务端 500 返回 HTML** | 前端 `resp.json()` 解析失败，报错信息看不懂 |
| 26 | **非法数值参数直接 500** | `int(data.get('temperature'))` 在 try 外面，抛异常 |
| 27 | **导出临时文件不清理** | 每次导出都在临时目录留一个 zip |
| 28 | **提示词随章节数无限膨胀** | 前情提要塞了**所有**前序章节，100 章就是几万字 |

---

## 🔴 第二轮修复 — 真实模型联调后发现的（2026-11-06 晚）

> 这一轮是接上真实模型（`192.168.1.100:1324` 本地 llama.cpp）跑全流程时发现的。

| # | 问题 | 根因 | 修复位置 |
|---|------|------|----------|
| 29 | **API Key 明文写进 `model_config.json`** | 连接成功后把整个 `_current_model_service` 落盘，key 一起写进了文件 | `api/routes.py` `connect_model()` —— 落盘时剔除 `apiKey` |
| 30 | **环境变量读不到（明明设了 `MINIMAX_API_KEY`）** | `model_service_info.get('apiKey', os.environ.get(...))` —— 字典里存了**空字符串**时 `.get()` 不会走默认值 | `services/model_service.py` `resolve_api_key()` |
| 31 | **`serviceType=openai` 被当成本地 llama.cpp** | `generate_section_content` / `generate_world_state_supplement` 的 if/elif 里漏了 `openai` 分支，落到 `else` 去调本地接口 | `services/model_service.py` `generate()` 统一分发 |
| 32 | **同一服务在不同文件里默认 endpoint 不一样** | routes.py 用 `anthropic/v1`，chapter_service/world_state 用 `v1/text/chatcompletion_v2` | `services/model_service.py` `resolve_endpoint()` |
| 33 | **Anthropic 协议的 system 放错位置** | 把 system 塞进 `messages` 当 `role:"system"`，Anthropic 规范要求顶层 `system` 字段 | `services/model_service.py` `generate_openai_compat()` |
| 34 | **世界状态多出一个叫 "appearance" 的假人物** | 补齐缺失字段时写成了 `state['characters'].setdefault('appearance', {})` —— 人物表里塞了个字段名 | `services/world_state_service.py` `apply_state_changes()` |
| 35 | **模型调用分发逻辑抄了 6 份** | 每处各写一份 if/elif,行为慢慢分叉 | 统一到 `model_service.generate()`，删掉 6 份副本 |
| 36 | **长正文生成到一半被掐断（Read timed out）** | `requests.post(..., timeout=300)` 固定 5 分钟；本地大模型生成 10000 tokens 的正文经常要好几分钟 | `services/model_service.py` `request_timeout()` —— 按 token 数估算，可用 `NOVEL_REQUEST_TIMEOUT` 覆盖 |

### 统一后的 API Key 规则

```
远端(minimax/openai)的 key:
  1. 环境变量 MINIMAX_API_KEY / OPENAI_API_KEY   ← 首选
  2. 界面上填的值                                ← 兜底(只存在内存里)
  3. 都没有 → 明确报错,不发空 Bearer 的请求
```

- 代码里**没有**任何明文 key
- `model_config.json` **永远不写** key（加载时也会把旧的 key 剔掉）
- 已加 `.gitignore`,`model_config.json` 和 `data/` 不入库

---

## 🟢 顺带清理

- 删掉 `static/app.js`、`static/style.css` 两份与 `static/js/`、`static/css/` **完全相同**的重复副本
  （移到了 `_unused/`，随时可取回）
- 删掉两个从未被调用的兼容类 `NovelService` / `ModelService`
  —— 里面的 `update_chapter` 用的还是那套错误的文件名规则，留着迟早被误用
- 删掉 `services/novel_service.py` 里与 `chapter_service.py` 重复的 5 个章节函数（行为不一致）
- 删掉从未被调用的 `mark_subsequent_sections_regenerating()`
- 删掉 `api/routes.py` 里与 `chapter_service._build_batch_outline_prompt` 重复的死函数
- `tests/test_web_ui.py` 原本写死了 `...` 和 `192.168.1.101`，
  改成可用环境变量覆盖；没装 playwright 时跳过而不是让整个测试收集失败
- `tests/test_all.py` 原本必须连 `127.0.0.1:5320` 且依赖固定 ID 的项目，
  改成用 Flask 测试客户端自建项目，任何机器上都能跑

---

## 📝 教训总结

1. **修完要验证**：BUGS.md 原来记着"已验证 ✅"，实际 12 个测试挂了 11 个 —— 验证记录不可信，跑一遍才算
2. **正则里的 `[::]` 是字符类**，只匹配半角冒号；中文场景必须写 `[：:]`
3. **raw string 里的 `\\s*` 是字面量反斜杠**，不是空白符
4. **同一个路由不能注册两次**，Werkzeug 只认第一个，后面的成了死代码
5. **模型输出和用户输入都是不可信数据**，进 `innerHTML` 前一律转义

---

## ✅ 验证方式

```bash
cd 写小说-修复
python -m pytest tests/ -v          # 87 passed, 1 skipped

# 起服务手工验证
python app.py 5407
# 浏览器打开 http://127.0.0.1:5407/
```

### 真实模型端到端

```bash
python tests/e2e_live_model.py       # 需要本地模型服务在 192.168.1.100:1324
```

实测结果（本地 llama.cpp，25B IQ4_XS）：

| 步骤 | 结果 |
|------|------|
| 连接检测 | 识别出 `local` 模型，serviceType 判定为 OpenAI 兼容接口 |
| 批量生成大纲 | 3/3 章落库，标题 + 300~420 字大纲 |
| 拆分章节 | 3000 字 / 1500 字 → 2 节 |
| 生成节正文 | 1807~1931 字，状态 `done`，已写盘 |
| 世界状态自动更新 | 林远情绪 `冷静的焦躁` → `极度警觉`，剧情/物品/环境同步更新 |
| 重新拆分 | 正文未被清空（1807 字保留） |
| 导出 | zip 正常，`novel.json` + `chapters/*.txt` |

对照实验：把同一段**真实模型输出**喂给原版解析器 → **匹配到 0 个章节，返回 None**；
喂给修复版 → 2 章全部正确提取（标题 + 目标 + 正文）。
