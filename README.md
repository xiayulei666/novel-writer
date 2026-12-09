# 写小说（novel-writer）

一个**本地运行**的 AI 辅助网络小说创作工具：Flask 后端 + 原生 JS 前端，
支持 llama.cpp / Ollama / LM Studio / textgen-webui / OpenAI 兼容 API / MiniMax 等模型服务。

> 在一份腾讯云生产环境快照的基础上修复了 28 个缺陷并开源。
> 完整修复清单见 [BUGS.md](BUGS.md)。

---

## 这是什么

面向长篇网文写作的本地工具，围绕「小说 → 章节 → 大纲 → 分节正文 → 世界状态」这条链路：

- **项目管理**：创建、编辑、删除、导入、导出（zip）小说项目
- **全局设定**：世界观、风格、主线剧情、人物设定
- **章节大纲**：批量生成大纲 → 确认 → 再编辑
- **正文生成**：按节生成正文、批量生成全部内容、随时停止
- **世界状态追踪**：随正文推进自动更新人物情绪、剧情、物品、环境

数据全部落在本地 `data/projects/<项目ID>/`，不依赖任何云服务。

---

## 快速开始

```bash
git clone https://github.com/xiayulei666/novel-writer.git
cd novel-writer

# 1. 装依赖（只有两个）
pip install -r requirements.txt

# 2. 起服务（端口随便挑一个）
python app.py 5407
# 浏览器打开 http://127.0.0.1:5407/
```

数据目录可以用环境变量改：

```bash
export NOVEL_DATA_DIR=/your/path/projects
```

**不需要**先配置模型服务就能打开界面 —— 可以在网页的「设置」里填，也可以用环境变量：

```bash
export MINIMAX_API_KEY=...      # 用 MiniMax 时
export OPENAI_API_KEY=...       # 用 OpenAI 时
```

本地模型（llama.cpp / Ollama / LM Studio）不需要 key。

---

## API Key 怎么配（重要）

**代码和配置文件里都不存明文 key。**

取值顺序：

1. 环境变量 `MINIMAX_API_KEY` / `OPENAI_API_KEY` ← **首选**
2. 界面上填的值 ← 兜底，只存在内存里，**不落盘**
3. 都没有 → 直接报错说明该设哪个环境变量，不会发出带空 Bearer 的请求

`model_config.json` 里**永远不会写** key（加载时也会把历史遗留的 key 剔掉），
`.gitignore` 里也排除了它和 `data/`。

---

## 跑测试

```bash
pip install -r requirements-dev.txt   # 主要是 pytest
python -m pytest tests/ -v
```

> `tests/test_web_ui.py` 需要 Playwright，没装会自动跳过（不会让测试失败）。
> 想跑就 `pip install playwright && playwright install chromium`。

| 文件 | 说明 |
|------|------|
| `tests/test_parse_outlines.py` | 大纲解析器（12 个用例，**原版 11 个失败**） |
| `tests/test_regression.py` | 本次修复的回归测试（每个缺陷一个用例，55 个） |
| `tests/test_all.py` | 界面/功能/异常全面测试（用 Flask 测试客户端，不需要起服务） |
| `tests/test_web_ui.py` | Playwright 端到端测试（没装 playwright 会跳过） |

当前状态：**87 passed, 1 skipped**

---

## 修了什么

完整清单见 [BUGS.md](BUGS.md)，挑重点说：

### 1. 大纲解析器基本不可用（最严重）

原版的章节标题正则用的是 `[::]` —— 这是**字符类**，只匹配半角冒号 `:`。
中文模型输出的章节标题是全角 `：`（`**第一章：惊蛰之乱**`），
所以**一个章节都匹配不到**，解析直接返回 `None`。

同一个函数里还有 `\\s*`（raw string 里是字面量反斜杠+s），
以及「只取最后一句话」的截断逻辑 —— BUGS.md 里写着「已修复」，其实一行都没改。

现在：全角/半角冒号都认、整段正文都保留、中文数字到九十九都支持。

### 2. 连接检测会撒谎

原版 `detect_service()` 探测失败返回 `None`，路由直接当成功返回，
前端于是显示「连接成功」；而 LM Studio / textgen-webui 分支**根本不探测**，
随便填个地址也「连接成功」。

现在：先探测后保存，探测失败明确返回 `CONNECTION_FAILED`，
LM Studio / textgen-webui 会真的去探 `/v1/models`。
另外修掉了「点一次检测就把已保存的 API Key 清空」的问题。

### 3. 会丢数据的地方

- 重新生成节摘要会清空已写好的正文
- 导入项目丢章节正文文件
- 章节正文写进去读不出来（标题含半角冒号时，读写用了不同的文件名规则）
- 停止批量生成后仍提示「生成完成」（停止异常被 `except Exception` 吞掉）

### 4. 安全

- **Zip Slip**：`extractall` 未校验成员路径，恶意 zip 能写到目录外 —— 已加路径白名单
- **存储型 XSS**：项目标题、章节标题、大纲、节标题全部直接拼 `innerHTML`，
  章节标题来自模型输出，等于把提示词注入变成脚本执行 —— 已全部改为转义或 `textContent`
- **章节数无上限**：`targetChapters` 传 10 亿会写满磁盘 —— 已限制

### 5. 模型调用

原来每个调用点各写一份 if/elif 分发，结果 endpoint 和 key 的取法都不一样
（有的读环境变量有的不读，`openai` 在两个地方漏掉后落到了本地 llama.cpp 分支）。
现在统一到 `model_service.generate()` 一个函数，行为不会分叉。

### 6. 其它

- 服务端所有错误现在都返回 JSON（原来 500 返回 HTML，前端只看到 `Unexpected token <`）
- 非法数值参数返回 400 而不是 500
- 前情提要只取最近 3 章（原来塞进所有前序章节，100 章就是几万字）
- 删掉了 `static/app.js`、`static/style.css` 两份完全相同的重复副本
- 删掉了两个从未被调用、且行为有分歧的兼容类 `NovelService` / `ModelService`

---

## 目录结构

```
novel-writer/
├── app.py                    Flask 入口（含全局 JSON 错误处理）
├── config.py                 BASE_DIR / DATA_DIR / LOG_LEVEL
├── api/routes.py             39 个 API 路由 + 大纲解析器
├── services/
│   ├── novel_service.py      项目增删改查、导入导出
│   ├── chapter_service.py    章节/节业务、一键生成
│   ├── model_service.py      模型连接与调用
│   └── world_state_service.py 世界状态追踪
├── static/js/app.js          前端主逻辑
├── static/css/style.css
├── templates/index.html
├── tests/                    测试套件
├── docs/                     原始设计文档
└── BUGS.md                   ★ 本次修复的完整清单
```

---

## 已知限制

- 前情提要截断到最近 3 章，是为了控制提示词长度；如果你写的章节之间跨度很大，
  可能需要调大 `services/chapter_service.py` 里的 `MAX_PREV_CHAPTERS`
- `services/chapter_service.py` 的 `batch_generate_all_content` 仍是「读-改-写」整个
  `novel.json`，批量生成期间同时手动编辑项目有互相覆盖的风险
- 本地大模型生成长正文很慢。超时时间按 token 数自动估算（`request_timeout()`），
  机器特别慢的话可以设 `NOVEL_REQUEST_TIMEOUT`（秒）强制指定

---

## 文档

| 文档 | 内容 |
|------|------|
| [BUGS.md](BUGS.md) | 28 个缺陷的完整清单与成因 |
| [DESIGN.md](DESIGN.md) | 技术设计 |
| [UI设计.md](UI设计.md) | 界面设计 |
| [TEST_CASES.md](TEST_CASES.md) | 测试用例清单 |
| [CODING_STANDARDS.md](CODING_STANDARDS.md) | 编码规范 |
| [docs/](docs/) | 原始需求与技术设计文档 |

---

## License

MIT，见 [LICENSE](LICENSE)。

（上游模型服务各自有独立的许可条款，本项目不包含任何模型权重。）
