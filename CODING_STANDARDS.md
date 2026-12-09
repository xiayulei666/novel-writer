# 编程规范

> 本项目所有代码必须遵循本文档规范。
> 最后更新：2026-04-20

---

## 一、Python（后端 / Flask）

### 1.1 代码风格

**参考标准**：PEP 8

| 规则 | 规范 |
|------|------|
| 缩进 | 4 个空格（不用 Tab） |
| 最大行长 | 100 字符（硬限制） |
| 空行 | 类定义之间 2 空行；方法之间 1 空行 |
| 导入顺序 | 标准库 → 第三方库 → 本项目模块；每组之间空一行 |
| 引号 | 优先使用单引号 `'string'`；需要转义时用双引号 |

### 1.2 命名规范

| 类型 | 规范 | 示例 |
|------|------|------|
| 变量/函数 | snake_case | `novel_id`, `get_chapter()` |
| 类名 | PascalCase | `NovelProject`, `ChapterService` |
| 常量 | UPPER_SNAKE_CASE | `MAX_CONTEXT_SIZE`, `DEFAULT_PORT` |
| 私有变量/方法 | 下划线前缀 | `_internal_state`, `_save_to_disk()` |
| 文件名 | snake_case | `novel_service.py`, `api_routes.py` |

**禁止**：
- 拼音命名
- 单字母变量（循环计数器除外：`i`, `j`, `k`）
- 过于简短（除非是广泛认可的缩写）

### 1.3 Docstring / 注释

所有公共模块、类、方法必须有 docstring：

```python
def get_chapter(novel_id: str, chapter_id: str) -> dict | None:
    """
    获取指定小说的指定章节。

    Args:
        novel_id: 小说项目 ID
        chapter_id: 章节 ID

    Returns:
        章节字典，包含所有大纲和内容字段；未找到返回 None。

    Raises:
        ValueError: novel_id 为空时
    """
```

行内注释：`# 注释内容`，与代码之间空一个空格。

### 1.4 类型注解

**必须使用类型注解**（函数签名中）：

```python
def count_words(text: str) -> int:
    return len(text)

def list_chapters(novel_id: str) -> list[dict]:
    ...
```

### 1.5 异常处理

```python
# 正确：明确异常类型，具体处理
try:
    data = json.loads(raw)
except json.JSONDecodeError as e:
    logger.warning(f"JSON 解析失败: {e}")
    return None

# 错误：裸 except + 过于宽泛
try:
    data = json.loads(raw)
except:
    return None
```

### 1.6 日志

使用标准 `logging` 模块，**禁止**使用 `print()` 调试：

```python
import logging
logger = logging.getLogger(__name__)

logger.info("项目创建成功: %s", novel_id)
logger.warning("文件写入失败: %s", str(e))
```

日志级别：
- `DEBUG`：开发调试
- `INFO`：正常运行信息
- `WARNING`：警告但可继续
- `ERROR`：错误

---

## 二、JavaScript / HTML / CSS（前端）

### 2.1 代码风格

| 规则 | 规范 |
|------|------|
| 缩进 | 4 个空格 |
| 最大行长 | 100 字符 |
| 语句末尾 | 始终使用分号 |
| 引号 | 单引号优先 |

### 2.2 命名规范

| 类型 | 规范 | 示例 |
|------|------|------|
| 变量/函数 | camelCase | `currentChapter`, `renderChapterList()` |
| 常量 | UPPER_SNAKE_CASE | `MAX_CONTEXT_SIZE` |
| DOM 元素 ID | kebab-case | `chapter-list`, `novel-title-input` |
| CSS 类名 | BEM（见 2.4） | `.chapter-item`, `.chapter-item__title` |
| 私有变量 | 下划线前缀 | `_cacheData`, `_updateUI()` |

### 2.3 函数规范

- 每个函数**只做一件事**
- 函数名用动词前缀：`get/`/`set/`/`render/`/`update/`/`save/`/`delete/`
- 避免过长的函数（超过 100 行考虑拆分）
- **所有事件处理函数统一加 `on` 前缀**：`onClick()`, `onChange()`, `onSubmit()`

### 2.4 CSS 命名（BEM）

本项目采用 **BEM**（Block-Element-Modifier）命名规范。

```
Block（块）
: 独立的界面组件
: `.chapter-item`

Element（元素）
: 属于 Block 的一部分
: `.chapter-item__title`, `.chapter-item__synopsis`

Modifier（修饰符）
: Block 或 Element 的变体
: `.chapter-item--active`, `.chapter-item__title--highlighted`
```

**命名规则**：
- Block 与 Element 之间用 `__` 分隔
- Modifier 用 `--` 分隔
- 全部小写，单词之间用 `-` 连接

### 2.5 HTML 结构

- 语义化标签：`nav` / `main` / `section` / `article` / `button` / `header`
- 禁止用 `<div>` 或 `<span>` 代替语义标签（除非无语义可用）
- ID 和 Class 名用描述性词汇，不用无意义名称（如 `div1`, `box2`）

### 2.6 CSS 规范

**禁止事项**：
- `!important`（除非是 utility class）
- 行内样式（`style="..."`）
- 超过 3 层的嵌套选择器
- ID 选择器（`.chapter-item` 而非 `#chapter-1`）

**必须事项**：
- CSS 变量（CSS Custom Properties）用于颜色/间距等常用值
- `box-sizing: border-box` 全局设置
- flex / grid 布局优先（不用 float）

```css
:root {
    --color-primary: #2C3E50;
    --color-accent: #E74C3C;
    --spacing-md: 16px;
}

* {
    box-sizing: border-box;
}
```

### 2.7 JavaScript 规范

- 使用 ES6+ 语法：`const` / `let` / 箭头函数 / 模板字符串 / 解构
- 禁止使用 `var`
- DOM 元素缓存到变量，不要每次查询：
```javascript
// 正确
const list = document.getElementById('chapter-list');

// 错误（每次访问都查询 DOM）
document.getElementById('chapter-list').innerHTML = '...';
document.getElementById('chapter-list').classList.add('active');
```

---

## 三、API 接口设计

### 3.1 REST 规范

**URL 命名**：
- 资源用**复数名词**：`/api/projects`, `/api/chapters`
- 嵌套资源：`/api/projects/:id/chapters/:cid`
- **禁止**在 URL 中使用动词：`/api/getProject`（错误）

**HTTP 方法对应**：

| 方法 | 用途 | 示例 |
|------|------|------|
| GET | 获取资源（列表或单个） | `GET /api/projects` / `GET /api/projects/1` |
| POST | 创建新资源 | `POST /api/projects` |
| PUT | 完整更新资源 | `PUT /api/projects/1` |
| DELETE | 删除资源 | `DELETE /api/projects/1` |

**请求体格式**：JSON

**响应格式**：
```json
// 成功
{ "data": { ... }, "message": "操作成功" }

// 失败
{ "error": "NOT_FOUND", "message": "项目不存在" }
```

### 3.2 错误码规范

| HTTP 状态码 | 含义 |
|------|------|
| 200 | 成功 |
| 201 | 创建成功 |
| 400 | 请求参数错误 |
| 404 | 资源不存在 |
| 409 | 资源冲突（如重复创建） |
| 500 | 服务器内部错误 |

---

## 四、Git 提交规范

### 4.1 Commit Message 格式

```
<类型>: <简短描述>

[可选的详细描述]
```

**类型**：
- `feat`：新功能
- `fix`：Bug 修复
- `docs`：文档改动
- `style`：格式改动（不影响功能）
- `refactor`：重构
- `test`：测试相关
- `chore`：构建/工具相关

**示例**：
```
feat: 新增章节字数单独设定功能

- 小说设置页增加每章目标字数输入
- 生成提示词时优先使用单章设定
- 章节大纲表增加字数列
```

---

## 五、文件组织结构

```
项目根目录/
├── app.py                  # Flask 应用入口
├── requirements.txt         # Python 依赖
├── config.py              # 配置
├── services/             # 业务逻辑
│   ├── __init__.py
│   ├── novel_service.py   # 小说项目管理
│   └── chapter_service.py # 章节管理
├── api/                  # API 路由
│   ├── __init__.py
│   └── routes.py
├── static/               # 静态资源
│   ├── css/
│   ├── js/
│   └── assets/
├── templates/            # HTML 模板（Jinja2）
└── data/               # 数据存储（JSON 文件）
    └── projects/
```

**每个 `.py` 文件顶部必须有 import 区块**：
```python
# 标准库
import json
import os
from datetime import datetime

# 第三方库
from flask import Blueprint, request, jsonify

# 本项目
from services.novel_service import NovelService
```

---

## 六、安全规范

1. **永远不要**在代码中硬编码密钥、密码、Token
2. 用户输入必须**校验和过滤**（尤其是路径操作）
3. 涉及文件操作时，防止路径遍历攻击
4. API 密钥等敏感信息通过环境变量或配置文件注入，不进入版本控制
