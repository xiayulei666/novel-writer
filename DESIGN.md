# 写小说 - AI 辅助小说创作工具

**项目代号**：Hermès & 可可猪 联合开发  
**版本**：v0.1.0（设计阶段）  
**最后更新**：2026-04-20

---

## 1. 技术架构图与说明

```
┌─────────────────────────────────────────────────────────┐
│                     前端 (Web UI)                        │
│   Flask (Jinja2) + HTML/CSS/JS + Markdown 渲染          │
│   ├── 小说项目管理界面                                   │
│   ├── 章节编辑器                                         │
│   ├── 角色管理面板                                       │
│   └── 大纲视图                                          │
└────────────────────┬────────────────────────────────────┘
                     │ HTTP REST API (JSON)
┌────────────────────▼────────────────────────────────────┐
│                     后端 (Flask)                        │
│   ├── 路由层 (routes/)                                  │
│   │   ├── /api/projects    — 小说项目管理               │
│   │   ├── /api/chapters    — 章节 CRUD                   │
│   │   ├── /api/outline     — 大纲生成/调整               │
│   │   ├── /api/generate    — 章节内容生成                │
│   │   └── /api/models      — 模型配置管理                │
│   ├── 业务逻辑层 (services/)                            │
│   │   ├── ProjectService   — 小说项目逻辑                │
│   │   ├── ChapterService   — 章节逻辑                    │
│   │   ├── OutlineService   — 大纲生成/调整逻辑           │
│   │   ├── GenerationService— 内容生成逻辑                │
│   │   └── ModelService     — 模型连接管理                │
│   └── 数据层 (data/)                                   │
│       └── JSON 配置文件（项目列表、章节索引）             │
└────────────────────┬────────────────────────────────────┘
                     │ API 调用（streaming / sync）
┌────────────────────▼────────────────────────────────────┐
│                     模型层 (Model Layer)                 │
│   ├── Ollama 连接器   — 连接本地/远程 Ollama             │
│   ├── llama.cpp 桥接 — REST API 封装                   │
│   ├── OpenAI 兼容接口 — 接入第三方 API 服务商            │
│   └── 多模型路由     — 根据任务类型选择合适模型           │
└─────────────────────────────────────────────────────────┘
```

### 架构说明

- **前端**：单页应用风格，通过 Flask 渲染模板，无需构建工具
- **后端**：Flask 微框架，模块化分层，拒绝 spaghetti code
- **存储**：文件系统（JSON索引 + 每章节独立 txt），轻量可迁移
- **模型**：统一抽象层，支持 Ollama / llama.cpp / OpenAI 兼容 API
- **Streaming**：章节生成采用流式输出（Server-Sent Events），实时显示进度

---

## 2. 模块划分

### 2.1 前端模块

| 模块 | 职责 | 技术栈 |
|------|------|--------|
| `static/` | 静态资源 | CSS, Vanilla JS |
| `templates/` | HTML 模板 | Jinja2 |
| `static/js/app.js` | 前端主逻辑 | ES6+, Fetch API |
| `static/js/editor.js` | 章节编辑器组件 | - |
| `static/js/roles.js` | 角色管理组件 | - |

### 2.2 后端模块

```
backend/
├── app.py              # Flask 入口，路由注册
├── config.py           # 配置管理（路径、默认模型）
├── routes/
│   ├── __init__.py
│   ├── projects.py     # /api/projects
│   ├── chapters.py     # /api/chapters
│   ├── outline.py      # /api/outline
│   ├── generate.py     # /api/generate
│   └── models.py       # /api/models
├── services/
│   ├── __init__.py
│   ├── project_service.py
│   ├── chapter_service.py
│   ├── outline_service.py
│   ├── generation_service.py
│   └── model_service.py
├── models/
│   ├── __init__.py
│   └── novel_project.py  # 数据模型（Project, Chapter, Role）
└── data/                 # JSON 存储（项目索引、配置）
```

### 2.3 模型层模块

```
llm/
├── base.py            # LLM 基类（抽象接口）
├── ollama_client.py   # Ollama 实现
├── llamacpp_client.py # llama.cpp REST API 实现
└── openai_client.py   # OpenAI 兼容接口实现
```

---

## 3. 多角色机制设计

### 3.1 角色定义

每个小说项目有独立的角色库，角色属性：

```json
{
  "id": "uuid",
  "name": "角色名",
  "description": "角色简介",
  "personality": "性格特征",
  "background": "背景故事",
  "appearance": "外貌特征",
  "speech_style": "说话风格",
  "avatar": "头像路径（可选）"
}
```

### 3.2 内置角色（AI Agent）

| 角色 | 代号 | 职责 |
|------|------|------|
| **小说家** | Author | 主笔，负责生成章节内容、润色文笔 |
| **策划师** | Planner | 负责生成/调整大纲，规划情节走向 |
| **审稿人** | Editor | 检查逻辑漏洞、角色一致性、剧情合理性 |
| **校对** | Proofreader | 错别字、病句、标点纠正 |

### 3.3 角色协作流程

```
用户请求生成第 N 章
        │
        ▼
┌─────────────────┐
│   Planner 请求  │ ← 发送：前 N-1 章内容 + 大纲
│  生成本章大纲     │
└────────┬────────┘
         │ 返回：章节大纲（JSON）
         ▼
┌─────────────────┐
│   Author 请求   │ ← 发送：章节大纲 + 角色设定 + 世界观
│  生成章节正文     │
└────────┬────────┘
         │ 流式返回正文
         ▼
┌─────────────────┐
│   Editor 请求   │ ← 发送：生成的章节内容
│  审稿反馈        │
└────────┬────────┘
         │ 返回：审稿意见
         ▼
    用户确认 / 修改 / 重新生成
```

### 3.4 角色控制系统

```python
class RoleController:
    """多角色调度器"""

    def __init__(self, llm_client):
        self.llm = llm_client
        self.roles = {
            "author": Role(
                name="小说家",
                system_prompt="你是一位资深小说家，擅长细腻的描写..."
            ),
            "planner": Role(
                name="策划师",
                system_prompt="你是一位故事策划师，擅长构建情节..."
            ),
            "editor": Role(
                name="审稿人",
                system_prompt="你是一位资深编辑，善于发现逻辑漏洞..."
            ),
        }

    def call_role(self, role_name: str, context: dict) -> str:
        """调用指定角色处理任务"""
        role = self.roles[role_name]
        return self.llm.chat(role.system_prompt, context)
```

---

## 4. 接口定义

### 4.1 项目管理

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/projects` | 获取所有小说项目 |
| POST | `/api/projects` | 创建新项目 |
| GET | `/api/projects/<id>` | 获取项目详情 |
| PUT | `/api/projects/<id>` | 更新项目信息 |
| DELETE | `/api/projects/<id>` | 删除项目 |

**创建项目请求体**：
```json
{
  "name": "我的玄幻小说",
  "description": "一个关于修仙的故事",
  "genre": "玄幻",
  "setting": "世界观设定..."
}
```

### 4.2 章节管理

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/projects/<pid>/chapters` | 获取章节列表 |
| POST | `/api/projects/<pid>/chapters` | 新增章节 |
| GET | `/api/projects/<pid>/chapters/<cid>` | 获取章节内容 |
| PUT | `/api/projects/<pid>/chapters/<cid>` | 更新章节（覆盖） |
| DELETE | `/api/projects/<pid>/chapters/<cid>` | 删除章节及后续 |
| POST | `/api/projects/<pid>/chapters/<cid>/insert` | 在当前章节后插入 |

### 4.3 大纲管理

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/projects/<pid>/outline` | 获取项目大纲 |
| POST | `/api/projects/<pid>/outline/generate` | AI 生成大纲 |
| PUT | `/api/projects/<pid>/outline` | 手动调整大纲 |
| POST | `/api/projects/<pid>/outline/expand` | AI 扩展某一章大纲 |

### 4.4 内容生成

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/projects/<pid>/generate/chapter` | 生成章节（同步） |
| POST | `/api/projects/<pid>/generate/chapter/stream` | 生成章节（流式，SSE） |
| POST | `/api/projects/<pid>/review/<cid>` | AI 审稿 |
| POST | `/api/projects/<pid>/polish/<cid>` | AI 润色 |

### 4.5 模型管理

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/models` | 获取已配置模型列表 |
| POST | `/api/models` | 添加模型配置 |
| PUT | `/api/models/<mid>` | 更新模型配置 |
| DELETE | `/api/models/<mid>` | 删除模型配置 |
| POST | `/api/models/<mid>/test` | 测试模型连接 |

**模型配置结构**：
```json
{
  "id": "ollama-local",
  "name": "本地 Ollama",
  "type": "ollama",           // ollama | llamacpp | openai
  "base_url": "http://192.168.1.100:11434",
  "model": "qwen2.5-7b",
  "api_key": "",              // 可选
  "enabled": true
}
```

---

## 5. 测试策略

### 5.1 分层测试

```
┌─────────────────────────────────────┐
│         E2E 测试（完整流程）          │
│  启动真实 Flask 服务 + 模拟浏览器     │
└──────────────┬──────────────────────┘
               ▼
┌─────────────────────────────────────┐
│         API 集成测试                 │
│  pytest + Flask test client          │
│  测试所有 REST 接口的正常/异常路径    │
└──────────────┬──────────────────────┘
               ▼
┌─────────────────────────────────────┐
│         单元测试（Service 层）        │
│  mock LLM 客户端，测试业务逻辑        │
│  验证大纲生成、章节索引更新等          │
└──────────────┬──────────────────────┘
               ▼
┌─────────────────────────────────────┐
│         组件测试（前端）              │
│  Jest / 原生 JS 测试 DOM 交互        │
└─────────────────────────────────────┘
```

### 5.2 自测清单（交付前必须全部通过）

#### 功能测试
- [ ] 创建新小说项目 → 项目列表显示
- [ ] 删除小说项目 → 文件夹及所有章节删除
- [ ] 新增章节 → txt 文件创建，索引更新
- [ ] 覆盖章节 → 原 txt 替换，内容更新
- [ ] 删除章节 → 后续章节全部删除
- [ ] 生成大纲 → JSON 大纲文件生成
- [ ] 生成章节 → txt 文件生成，流式输出正常
- [ ] 切换模型 → API 请求发往正确地址

#### 模型层测试
- [ ] Ollama 连接 → 健康检查通过
- [ ] llama.cpp 连接 → 生成正常返回
- [ ] OpenAI 兼容接口 → 流式输出正常

#### 边界测试
- [ ] 空大纲生成大纲 → 报错提示而非崩溃
- [ ] 模型连接失败 → 前端显示友好错误，不卡死
- [ ] 章节内容为空 → 允许保存，不报错
- [ ] 并发生成同一章节 → 后者等待或报错，不覆盖

### 5.3 测试工具

```bash
# 运行所有测试
pytest tests/ -v

# 运行带覆盖率
pytest tests/ --cov=backend --cov-report=html

# E2E 测试
python -m pytest tests/e2e/ --headed  # 需要 selenium
```

### 5.4 CI 流程（预留）

```yaml
# .github/workflows/test.yml
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run unit tests
        run: pytest tests/unit/ -q
      - name: Run API tests
        run: pytest tests/api/ -q
      - name: E2E smoke test
        run: python tests/e2e/smoke_test.py
```

---

## 6. 文件结构（完整预览）

```

├── DESIGN.md              # 本文档
├── README.md              # 项目说明（后续编写）
├── requirements.txt       # Python 依赖
├── app/
│   ├── app.py             # Flask 入口
│   ├── config.py          # 配置
│   ├── routes/            # 路由层
│   ├── services/          # 业务逻辑层
│   ├── models/            # 数据模型
│   └── llm/               # 模型抽象层
├── data/                  # 项目数据（运行生成）
│   └── projects/          # 各小说项目文件夹
│       └── [project-id]/
│           ├── project.json
│           ├── outline.json
│           ├── roles.json
│           └── chapters/
│               ├── 001_大纲.txt
│               ├── 002_第一章 xxx.txt
│               └── ...
├── tests/
│   ├── unit/
│   ├── api/
│   └── e2e/
└── static/
    └── js/
```

---

## 7. 实施计划（v0.1）

1. **Phase 1**：项目脚手架 + 模型层抽象
2. **Phase 2**：后端 API 开发（项目/章节 CRUD）
3. **Phase 3**：前端界面开发
4. **Phase 4**：大纲生成 + 章节生成功能
5. **Phase 5**：多角色机制实现
6. **Phase 6**：完整测试 + 文档

---

*Hermès & 可可猪 联合出品*
