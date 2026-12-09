"""
章节管理服务
"""
import json
import logging
import os
import re

from config import DATA_DIR
from services.novel_service import (
    get_project,
    _get_novel_json_path,
    _validate_project_id,
    _get_project_dir,
    _get_chapters_dir,
    _chapter_filename,
    _safe_chapter_title,
)

logger = logging.getLogger(__name__)

# 正文生成系统提示词
CONTENT_SYSTEM_PROMPT = "小说作家。直接输出正文内容,不要前缀后缀。"

# ==============================================
# 批量生成停止标志（模块级）
# ==============================================
_batch_generate_stop_flag = False

def set_batch_generate_stop():
    """设置停止标志"""
    global _batch_generate_stop_flag
    _batch_generate_stop_flag = True
    logger.info("批量生成停止标志已设置")

def reset_batch_generate_stop():
    """重置停止标志"""
    global _batch_generate_stop_flag
    _batch_generate_stop_flag = False

def is_batch_generate_stopped():
    """检查是否请求停止"""
    return _batch_generate_stop_flag

class BatchGenerateStoppedException(Exception):
    """批量生成被用户停止"""
    pass



def list_chapters(project_id: str) -> list[dict]:
    """
    获取项目所有章节的列表(不含正文内容)。

    Args:
        project_id: 项目 ID

    Returns:
        章节信息列表

    Raises:
        ValueError: project_id 包含非法字符或项目不存在
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    chapters = []
    for ch_id, ch_data in project["chapters"].items():
        chapters.append({
            "id": ch_data.get("id", ch_id),
            "title": ch_data.get("title", f"第{ch_data.get('order', 0)}章"),
            "order": ch_data.get("order", 0),
            "outlineStatus": ch_data.get("outlineStatus", "pending"),
            "contentStatus": ch_data.get("contentStatus", "empty"),
            "wordCount": ch_data.get("wordCount"),
            "synopsis": ch_data.get("synopsis", ""),
            "outline": ch_data.get("outline", ""),
            "plot": ch_data.get("plot", ""),
            "characters": ch_data.get("characters", ""),
            "goal": ch_data.get("goal", "")
        })

    chapters.sort(key=lambda x: x["order"])
    return chapters


def get_chapter(project_id: str, chapter_id: str) -> dict:
    """
    获取单章节详情,包含正文内容(如有)。

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID

    Returns:
        章节详情字典

    Raises:
        ValueError: project_id 或 chapter_id 包含非法字符,或项目/章节不存在
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    chapter = project["chapters"].get(chapter_id)
    if not chapter:
        raise ValueError(f"章节不存在: {chapter_id}")

    result = dict(chapter)

    # 读取正文文件
    try:
        file_path = os.path.join(
            _get_chapters_dir(project_id),
            _chapter_filename(chapter["order"], _safe_chapter_title(chapter["order"], chapter["title"]))
        )
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as f:
                result["content"] = f.read()
        else:
            result["content"] = ""
    except Exception as e:
        logger.warning("读取章节内容失败 %s/%s: %s", project_id, chapter_id, str(e))
        result["content"] = ""

    return result


def update_chapter(project_id: str, chapter_id: str, data: dict) -> dict:
    """
    更新章节的大纲信息或内容。

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID
        data: 要更新的数据(outlineStatus, contentStatus, synopsis, plot 等)

    Returns:
        更新后的章节数据

    Raises:
        ValueError: project_id 或 chapter_id 非法,或项目/章节不存在
    """
    _validate_project_id(project_id)
    novel_json_path = _get_novel_json_path(project_id)

    if not os.path.exists(novel_json_path):
        raise ValueError(f"项目不存在: {project_id}")

    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]

    # 更新大纲字段
    outline_fields = ["title", "outlineStatus", "contentStatus", "outline", "synopsis",
                       "plot", "characters", "goal", "wordCount", "requirement"]
    for field in outline_fields:
        if field in data:
            chapter[field] = data[field]
    # 简化:outline 字段优先,如果只有 outline 则写入 synopsis
    if "outline" in data and data["outline"]:
        chapter["synopsis"] = data["outline"]

    # 如果有内容,写入文件
    if "content" in data:
        chapters_dir = _get_chapters_dir(project_id)
        os.makedirs(chapters_dir, exist_ok=True)
        # 生成文件名时,只使用标题的主要部分(去掉超长的副标题/大纲)
        # 必须和 get_chapter 用同一个 _safe_chapter_title,否则写进去读不出来
        main_title = _safe_chapter_title(chapter["order"], chapter.get("title", ""))
        filename = _chapter_filename(chapter["order"], main_title)
        file_path = os.path.join(chapters_dir, filename)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(data["content"])

        if data.get("contentStatus") == "done":
            chapter["contentStatus"] = "done"
        elif data.get("contentStatus") == "empty":
            chapter["contentStatus"] = "empty"

    project["chapters"][chapter_id] = chapter

    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info("章节更新成功: %s/%s", project_id, chapter_id)
    return get_chapter(project_id, chapter_id)


def update_chapter_sections(project_id: str, chapter_id: str, sections: list) -> dict:
    """
    更新章节的节摘要(不生成正文)

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID
        sections: 节摘要列表

    Returns:
        更新后的章节数据
    """
    _validate_project_id(project_id)
    novel_json_path = _get_novel_json_path(project_id)

    if not os.path.exists(novel_json_path):
        raise ValueError(f"项目不存在: {project_id}")

    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    existing = chapter.get("sections", {}) or {}

    # 更新 sections
    # 只刷新摘要相关字段,已生成好的正文必须保留 ——
    # 之前这里整体重建 sections,导致"重新生成节摘要"会把已写好的正文清空
    sections_dict = {}
    for index, sec in enumerate(sections):
        sid = str(sec.get("order") or (index + 1))
        old = existing.get(sid, {})
        sections_dict[sid] = {
            "id": sid,
            "title": sec.get("title") or old.get("title") or f"第{sid}节",
            "outline": sec.get("outline") or "",
            "content": old.get("content", ""),
            "contentStatus": old.get("contentStatus", "pending"),
            "wordCount": old.get("wordCount") or sec.get("wordCount") or 1500,
            "order": int(sec.get("order") or (index + 1)),
            "sectionOutlineGenerated": True  # 防止一键生成时重复生成节摘要
        }

    # 新摘要里没有的旧节也要保留,不能凭空消失
    for sid, old in existing.items():
        if sid not in sections_dict:
            sections_dict[sid] = old

    chapter["sections"] = sections_dict

    # 保存
    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"保存节摘要: {project_id}/{chapter_id}, {len(sections_dict)}节")
    return chapter


def delete_chapter(project_id: str, chapter_id: str) -> bool:
    """
    删除章节文件。

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID

    Returns:
        是否删除成功

    Raises:
        ValueError: project_id 或 chapter_id 非法,或项目不存在
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    # 删除正文文件
    try:
        chapter = project["chapters"][chapter_id]
        file_path = os.path.join(
            _get_chapters_dir(project_id),
            _chapter_filename(chapter["order"], _safe_chapter_title(chapter["order"], chapter["title"]))
        )
        if os.path.exists(file_path):
            os.remove(file_path)
    except Exception as e:
        logger.warning("删除章节文件失败 %s/%s: %s", project_id, chapter_id, str(e))

    # 从 novel.json 中移除
    novel_json_path = _get_novel_json_path(project_id)
    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    del project["chapters"][chapter_id]

    # 重新排序
    remaining = sorted(project["chapters"].values(), key=lambda x: x["order"])
    new_chapters = {}
    for i, ch in enumerate(remaining, 1):
        ch["order"] = i
        ch["id"] = str(i)
        new_chapters[str(i)] = ch

    project["chapters"] = new_chapters
    project["targetChapters"] = len(remaining)

    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info("章节删除成功: %s/%s", project_id, chapter_id)
    return True


def regenerate_chapter(project_id: str, chapter_id: str) -> dict:
    """
    重新生成章节:清空当前章节及所有后续章节的内容文件。

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID

    Returns:
        更新后的项目数据

    Raises:
        ValueError: project_id 或 chapter_id 非法,或项目/章节不存在
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    current_order = project["chapters"][chapter_id]["order"]

    # 清空后续章节内容
    novel_json_path = _get_novel_json_path(project_id)
    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    for ch_id, ch_data in project["chapters"].items():
        if ch_data["order"] >= current_order:
            # 删除正文文件(文件名规则必须和 get_chapter 一致,否则删不掉)
            try:
                file_path = os.path.join(
                    _get_chapters_dir(project_id),
                    _chapter_filename(ch_data["order"], _safe_chapter_title(ch_data["order"], ch_data.get("title", "")))
                )
                if os.path.exists(file_path):
                    os.remove(file_path)
            except Exception as e:
                logger.warning("删除章节内容失败 %s/%s: %s", project_id, ch_id, str(e))

            # 重置状态
            ch_data["contentStatus"] = "empty"
            ch_data["synopsis"] = ""
            ch_data["plot"] = ""
            ch_data["characters"] = ""
            ch_data["goal"] = ""

    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info("章节重新生成(清空后续): %s/%s", project_id, chapter_id)
    return project


# ============================================================================
# 节(Sections)管理 - v1.1 新增
# ============================================================================

def list_sections(project_id: str, chapter_id: str) -> list[dict]:
    """
    获取章节下的所有节

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID

    Returns:
        节信息列表
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    sections = chapter.get("sections", {})

    result = []
    for sid, section in sections.items():
        result.append({
            "id": section.get("id", sid),
            "title": section.get("title", ""),
            "outline": section.get("outline", ""),
            "content": section.get("content", ""),
            "contentStatus": section.get("contentStatus", "pending"),
            "wordCount": section.get("wordCount", 0),
            "order": section.get("order", int(sid))
        })

    result.sort(key=lambda x: x["order"])
    return result


def get_section(project_id: str, chapter_id: str, section_id: str) -> dict:
    """
    获取某一节详情
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    sections = chapter.get("sections", {})

    if section_id not in sections:
        return None

    section = sections[section_id]
    return {
        "id": section.get("id", section_id),
        "title": section.get("title", ""),
        "outline": section.get("outline", ""),
        "content": section.get("content", ""),
        "contentStatus": section.get("contentStatus", "pending"),
        "wordCount": section.get("wordCount", 0),
        "order": section.get("order", int(section_id))
    }


def create_section(project_id: str, chapter_id: str, data: dict) -> dict:
    """
    在章节下新增一节
    """
    _validate_project_id(project_id)
    novel_json_path = _get_novel_json_path(project_id)

    if not os.path.exists(novel_json_path):
        raise ValueError(f"项目不存在: {project_id}")

    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    sections = chapter.get("sections", {})

    # 创建新节
    section_id = str(len(sections) + 1)
    section = {
        "id": section_id,
        "title": data.get("title", f"第{len(sections) + 1}节"),
        "outline": data.get("outline", ""),
        "content": "",
        "contentStatus": "pending",
        "wordCount": 0,
        "order": len(sections) + 1
    }

    sections[section_id] = section
    chapter["sections"] = sections
    project["chapters"][chapter_id] = chapter

    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"创建节: {project_id}/{chapter_id}/{section_id}")
    return section


def update_section(project_id: str, chapter_id: str, section_id: str, data: dict) -> dict:
    """
    更新某一节
    """
    _validate_project_id(project_id)
    novel_json_path = _get_novel_json_path(project_id)

    if not os.path.exists(novel_json_path):
        raise ValueError(f"项目不存在: {project_id}")

    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    sections = chapter.get("sections", {})

    if section_id not in sections:
        raise ValueError(f"节不存在: {section_id}")

    section = sections[section_id]

    # 更新字段
    for field in ["title", "outline", "content", "contentStatus", "wordCount", "order"]:
        if field in data:
            section[field] = data[field]

    sections[section_id] = section
    chapter["sections"] = sections
    project["chapters"][chapter_id] = chapter

    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"更新节: {project_id}/{chapter_id}/{section_id}")
    return section


def delete_section(project_id: str, chapter_id: str, section_id: str) -> bool:
    """
    删除某一节
    """
    _validate_project_id(project_id)
    novel_json_path = _get_novel_json_path(project_id)

    if not os.path.exists(novel_json_path):
        raise ValueError(f"项目不存在: {project_id}")

    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    sections = chapter.get("sections", {})

    if section_id not in sections:
        raise ValueError(f"节不存在: {section_id}")

    # 删除节
    del sections[section_id]

    # 重新排序
    sections_sorted = sorted(sections.values(), key=lambda x: x.get("order", 0))
    new_sections = {}
    for i, sec in enumerate(sections_sorted, 1):
        sec["order"] = i
        sid = str(i)
        sec["id"] = sid
        new_sections[sid] = sec

    chapter["sections"] = new_sections
    project["chapters"][chapter_id] = chapter

    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"删除节: {project_id}/{chapter_id}/{section_id}")
    return True


def split_chapter_into_sections(project_id: str, chapter_id: str,
                                  target_word_count: int = 3000,
                                  section_word_count: int = 1500,
                                  section_outlines: list = None) -> dict:
    """
    将章节按字数拆分为多个节

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID
        target_word_count: 目标字数(章节总字数)
        section_word_count: 每节目标字数

    Returns:
        拆分后的节列表
    """
    _validate_project_id(project_id)
    novel_json_path = _get_novel_json_path(project_id)

    if not os.path.exists(novel_json_path):
        raise ValueError(f"项目不存在: {project_id}")

    with open(novel_json_path, "r", encoding="utf-8") as f:
        project = json.load(f)

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    outline = chapter.get("outline", "") or chapter.get("synopsis", "") or ""

    # 使用 target_word_count 计算节数,而不是 outline 长度
    # section_count = ceiling(target_word_count / section_word_count)
    if not target_word_count or target_word_count <= 0:
        target_word_count = 3000  # 默认3000字

    if not section_word_count or section_word_count <= 0:
        section_word_count = 1500  # 默认1500字

    section_count = max(1, (target_word_count + section_word_count - 1) // section_word_count)

    # 将大纲按节数平均分配,每节获得一部分大纲内容
    sections = {}

    # 已经写好的正文要保住 —— 重新拆分只是换摘要,不该把内容抹掉
    existing = chapter.get("sections", {}) or {}

    def _make_section(sid, title, sec_outline, order):
        old = existing.get(sid, {})
        return {
            "id": sid,
            "title": title,
            "outline": sec_outline,
            "content": old.get("content", ""),
            "contentStatus": old.get("contentStatus", "pending"),
            "wordCount": section_word_count,
            "order": order,
            "sectionOutlineGenerated": True  # 无需重复生成节摘要
        }

    # 如果提供了 section_outlines,使用它
    if section_outlines and len(section_outlines) > 0:
        for i, sec in enumerate(section_outlines):
            sid = str(i + 1)
            sections[sid] = _make_section(
                sid, sec.get("title") or f"第{i + 1}节", sec.get("outline") or "", i + 1
            )
    elif outline:
        # 将大纲分成 section_count 个部分
        outline_chars = len(outline)
        chars_per_section = (outline_chars + section_count - 1) // section_count

        for i in range(section_count):
            start = i * chars_per_section
            end = min((i + 1) * chars_per_section, outline_chars)
            section_outline = outline[start:end].strip()

            sid = str(i + 1)
            sections[sid] = _make_section(
                sid, f"第{i + 1}节", section_outline or "(此节内容)", i + 1
            )
    else:
        # 没有大纲时,创建空白节
        for i in range(section_count):
            sid = str(i + 1)
            sections[sid] = _make_section(sid, f"第{i + 1}节", "(此节内容)", i + 1)

    # 更新章节
    chapter["sections"] = sections
    chapter["wordCount"] = target_word_count
    project["chapters"][chapter_id] = chapter

    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"拆分章节 {chapter_id} 为 {section_count} 节(目标字数:{target_word_count})")

    return {
        "chapterId": chapter_id,
        "totalWordCount": target_word_count,
        "sectionCount": section_count,
        "sections": list(sections.values())
    }


def build_section_outlines_prompt(chapter: dict, section_count: int, target_word_count: int) -> tuple:
    """
    构建生成节摘要的提示词

    Returns:
        (system_prompt, user_prompt)
    """
    from services.novel_service import get_project, _get_novel_json_path

    project_id = chapter.get('project_id')
    project = get_project(project_id) if project_id else {"title": "未命名", "world": "", "style": "无特定风格"}

    chapter_title = chapter.get('title', '')
    chapter_synopsis = chapter.get('outline', '') or chapter.get('synopsis', '')

    style = project.get('style', '')
    system_prompt = f"""小说作家。你需要根据章节大纲,为该章节的每一节撰写摘要。
Writing Style: {style or '无特定风格'}
Constraints:
- 每节摘要150-300字
- 摘要应该包含本节的核心情节、关键人物、场景
- 摘要要有画面感,能指导后续正文创作
- 直接输出JSON格式,不要前缀后缀"""

    user_prompt = f"""小说标题:{project.get('title', '未命名')}
写作风格:{project.get('style') or '无特定风格'}
章节标题:{chapter_title}
章节目标字数:约{target_word_count}字
章节大纲:
{chapter_synopsis}

请为该章节生成{section_count}节摘要。每节摘要应包含:
- 核心情节
- 关键人物
- 场景描写
- 与前后的衔接点

输出格式(JSON数组):
{{"sections": [
  {{"order": 1, "title": "第1节标题", "outline": "摘要内容..."}},
  {{"order": 2, "title": "第2节标题", "outline": "摘要内容..."}},
  ...
]}}
"""

    return system_prompt, user_prompt


def generate_section_outlines(project_id: str, chapter_id: str,
                             target_word_count: int,
                             section_word_count: int,
                             model_service_info: dict) -> dict:
    """
    为章节的每一节生成摘要

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID
        target_word_count: 章节总字数
        section_word_count: 每节目标字数
        model_service_info: 模型服务信息

    Returns:
        节摘要列表
    """
    from services import model_service

    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    chapter = project["chapters"].get(chapter_id)
    if not chapter:
        raise ValueError(f"章节不存在: {chapter_id}")

    if not target_word_count or target_word_count <= 0:
        target_word_count = 3000
    if not section_word_count or section_word_count <= 0:
        section_word_count = 1500
    section_count = max(1, (target_word_count + section_word_count - 1) // section_word_count)

    # 构建提示词
    system_prompt, user_prompt = build_section_outlines_prompt(chapter, section_count, target_word_count)

    # 调用模型生成
    try:
        result = model_service.generate(
            user_prompt, model_service_info,
            temperature=0.5, top_p=0.85, max_tokens=10000,
            system=system_prompt
        )

        # 解析JSON结果
        import re
        import json

        # 清理输出中的噪音
        cleaned = result.strip()
        cleaned = re.sub(r'^```json\s*', '', cleaned)
        cleaned = re.sub(r'^```\s*$', '', cleaned)
        cleaned = re.sub(r'<\|channel\|>[^<]*<\|channel\]|<[^>]+>', '', cleaned)

        sections_data = None

        # 方法1: 尝试完整解析
        try:
            data = json.loads(cleaned)
            if "sections" in data:
                sections_data = data["sections"]
            elif isinstance(data, list):
                sections_data = data
        except json.JSONDecodeError:
            # 方法2: 提取数组 [...]
            json_match = re.search(r'\[\s*\{[\s\S]*?\}\s*\]', cleaned)
            if json_match:
                try:
                    sections_data = json.loads(json_match.group())
                except:
                    pass

            # 方法3: 提取 {"sections": [...]}
            if not sections_data:
                obj_match = re.search(r'\{\s*"sections"\s*:\s*\[[\s\S]*?\]\s*\}', cleaned)
                if obj_match:
                    try:
                        obj = json.loads(obj_match.group())
                        sections_data = obj.get("sections", [])
                    except:
                        pass

        if sections_data and len(sections_data) > 0:
            # 更新章节的sections数据
            for i, sec_data in enumerate(sections_data):
                sid = str(i + 1)
                if sid in chapter.get("sections", {}):
                    chapter["sections"][sid]["outline"] = sec_data.get("outline", "") or sec_data.get("title", f"第{i+1}节")

            # 保存项目数据
            novel_json_path = _get_novel_json_path(project_id)
            with open(novel_json_path, "w", encoding="utf-8") as f:
                json.dump(project, f, ensure_ascii=False, indent=2)

            logger.info(f"生成节摘要: {project_id}/{chapter_id}, {len(sections_data)}节")

            return {
                "chapterId": chapter_id,
                "sectionCount": len(sections_data),
                "sections": sections_data
            }
        else:
            raise ValueError(f"无法解析AI输出: {cleaned[:500]}")

    except Exception as e:
        logger.exception("生成节摘要失败")
        raise ValueError(f"生成节摘要失败: {str(e)}")


def generate_section_content(project_id: str, chapter_id: str, section_id: str,
                            model_service_info: dict) -> dict:
    """
    生成某一节的正文

    Args:
        project_id: 项目 ID
        chapter_id: 章节 ID
        section_id: 节 ID
        model_service_info: 模型服务信息 {host, port, model, type}

    Returns:
        生成结果
    """
    from services import model_service

    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    if chapter_id not in project["chapters"]:
        raise ValueError(f"章节不存在: {chapter_id}")

    chapter = project["chapters"][chapter_id]
    sections = chapter.get("sections", {})

    if section_id not in sections:
        raise ValueError(f"节不存在: {section_id}")

    section = sections[section_id]

    # 构建提示词
    prompt = _build_section_content_prompt(project_id, project, chapter, section)

    # 调用模型
    generated = model_service.generate(
        prompt, model_service_info,
        temperature=0.7, top_p=0.9, max_tokens=10000,
        system=CONTENT_SYSTEM_PROMPT
    )

    # 清理输出
    import re
    clean = re.sub(r'<\|channel\|>[^<]*<\|channel\]|<[^>]+>', '', generated)
    clean = clean.strip()

    # ==========================================
    # 解析状态变化并更新世界状态（从原始内容中提取）
    # ==========================================
    try:
        from services.world_state_service import parse_chapter_state_changes, apply_state_changes
        changes = parse_chapter_state_changes(clean)
        if changes and any(changes.values()):
            apply_state_changes(project_id, changes)
            logger.info(f"世界状态已更新 (章节 {chapter_id}/{section_id})")
    except Exception as e:
        logger.warning(f"解析/更新世界状态失败: {e}")
    # ==========================================

    # 提取并移除【本章状态变化】部分（从clean中彻底删除，不影响正文展示）
    state_change_match = re.search(r'【本章状态变化】.*', clean, re.DOTALL)
    if state_change_match:
        clean = clean[:state_change_match.start()].strip()

    # 更新节
    section["content"] = clean
    section["contentStatus"] = "done"
    section["wordCount"] = len(clean)

    # 保存
    novel_json_path = _get_novel_json_path(project_id)
    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"生成节正文: {project_id}/{chapter_id}/{section_id}, {len(clean)}字")

    return {
        "sectionId": section_id,
        "content": clean,
        "wordCount": len(clean),
        "status": "done"
    }


def _build_section_content_prompt(project_id: str, project: dict, chapter: dict, section: dict) -> str:
    """
    构建节正文生成的提示词
    """
    lines = []

    # System Prompt
    lines.append("=== SYSTEM PROMPT ===")
    style = project.get('style', '')
    world = project.get('world', '')

    # 风格始终保留，背景设定作为补充
    lines.append(f"Role: 小说作家\nWriting Style: {style or '无特定风格'}")
    if world:
        lines.append(f"背景设定:\n{world}")

    lines.append("Core Task: 根据提供的大纲,创作生动的正文内容")
    lines.append("Constraints:")
    lines.append("- 直接输出正文,不要前缀后缀")
    lines.append("- 保持文风一致")
    lines.append("- 注意感官细节和心理描写")
    lines.append("- 承上启下,与前后情节自然衔接")

    # 目标字数
    target_words = section.get('wordCount', 1500)
    lines.append(f"- 正文字数要求:{target_words}字左右(允许±10%波动)")
    lines.append("")

    # User Prompt
    lines.append("=== USER PROMPT ===")
    lines.append("")
    lines.append(f"小说标题:{project.get('title', '未命名')}")
    lines.append(f"写作风格:{project.get('style') or '无特定风格'}")
    if project.get('plot'):
        lines.append(f"主线剧情:{project.get('plot')}")
    if project.get('chars'):
        lines.append(f"主要人物:{project.get('chars')}")

    lines.append("")
    lines.append("=== 全本章节大纲 ===")
    # 排序所有章节
    all_chapters = sorted(project.get('chapters', {}).values(), key=lambda x: x.get('order', 0))
    current_order = chapter.get('order', 0)

    for ch in all_chapters:
        ch_order = ch.get('order', 0)
        ch_title = ch.get('title', '未命名')
        ch_synopsis = ch.get('outline') or ch.get('synopsis') or ''
        ch_words = ch.get('wordCount', 0)

        marker = ">>> " if ch_order == current_order else "    "
        lines.append(f"{marker}第{ch_order}章 {ch_title} ({ch_words}字)")
        if ch_synopsis:
            lines.append(f"     大纲:{ch_synopsis[:150]}...")

    lines.append("")
    lines.append(f"=== 本章信息 ===")
    lines.append(f"章节标题：{chapter.get('title', '')}")

    # 章节大纲
    chapter_synopsis = chapter.get('synopsis', '') or chapter.get('outline', '')
    if chapter_synopsis:
        lines.append(f"章节大纲：{chapter_synopsis[:500]}")

    # ==========================================
    # 【前情提要】跨章节衔接：收集前序章节的正文摘要
    # 只取最近 MAX_PREV_CHAPTERS 章 —— 全部带上会让提示词涨到几万字,
    # 既超出上下文预算,也会让模型重复旧情节
    # ==========================================
    MAX_PREV_CHAPTERS = 3
    prev_chapters = [ch for ch in all_chapters if ch.get('order', 0) < current_order]
    prev_chapters = prev_chapters[-MAX_PREV_CHAPTERS:]

    prev_chapters_synopsis_lines = []
    for prev_ch in prev_chapters:
        prev_ch_order = prev_ch.get('order', 0)
        # 收集该章节所有节的正文
        sections_in_prev = sorted(prev_ch.get('sections', {}).values(), key=lambda x: x.get('order', 0))
        prev_ch_content = []
        for sec in sections_in_prev:
            if sec.get('content'):
                prev_ch_content.append(sec.get('content', '')[:800])
        if prev_ch_content:
            combined = '\n'.join(prev_ch_content)
            prev_chapters_synopsis_lines.append(
                f"第{prev_ch_order}章「{prev_ch.get('title', '未命名')}」：{combined[:600]}"
            )
        else:
            # 如果没有正文，用大纲摘要
            prev_outline = prev_ch.get('outline') or prev_ch.get('synopsis') or ''
            prev_chapters_synopsis_lines.append(
                f"第{prev_ch_order}章「{prev_ch.get('title', '未命名')}」：{prev_outline[:200]}"
            )

    if prev_chapters_synopsis_lines:
        lines.append("")
        lines.append("【前情提要】（前序章节摘要）")
        for syn_line in prev_chapters_synopsis_lines:
            lines.append(syn_line[:400])
    # ==========================================

    lines.append("")
    lines.append(f"=== 本节信息 ===")
    lines.append(f"节标题:{section.get('title', '')}")
    lines.append(f"节大纲:{section.get('outline', '')}")
    lines.append(f"目标字数:约{target_words}字")

    # ==========================================
    # 注入世界状态（从 world_state_service 读取）
    # ==========================================
    try:
        from services.world_state_service import get_world_state, build_world_state_prompt_block
        state = get_world_state(project_id)
        if state:
            state_block = build_world_state_prompt_block(state, current_order)
            lines.append(state_block)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"无法加载世界状态: {e}")
    # ==========================================

    # 获取所有节用于上下文衔接
    all_sections = sorted(chapter.get('sections', {}).values(), key=lambda x: x.get('order', 0))
    current_order = section.get('order', 0)

    # 收集前面最多2节的正文(用于上下文),避免内容过长导致重复
    # 只取最近2节，避免上下文过于冗长
    prev_sections_for_context = [sec for sec in all_sections
                                  if sec.get('order') < current_order and sec.get('content')]
    prev_sections_for_context = prev_sections_for_context[-2:]  # 只保留最近2节

    if prev_sections_for_context:
        lines.append("")
        lines.append("【前情提要】(本章前1-2节摘要,仅衔接用)")
        for sec in prev_sections_for_context:
            # 每节只取前150字,足够衔接即可,避免冗长导致重复
            content_preview = sec.get('content', '')[:150]
            lines.append(f"第{sec.get('order', 0)}节:{content_preview}")

    # 后续预告
    next_section = None
    for sec in all_sections:
        if sec.get('order') == current_order + 1:
            next_section = sec

    if next_section:
        # 只显示下一节标题，不显示大纲，避免模型提前"剧透"导致内容重复
        lines.append("")
        lines.append(f"【后续预告】下一节: {next_section.get('title', '')}")

    lines.append("")
    lines.append(f"请根据以上信息撰写本节内容,目标字数约{target_words}字。")
    lines.append("")
    lines.append("【重要】正文写完后,在正文末尾输出【本章状态变化】,格式如下:")
    lines.append("【本章状态变化】")
    lines.append("人物状态：人物名：属性[旧值→新值]；人物名2：属性[旧值→新值]")
    lines.append("剧情状态：当前阶段[变化]；新增事件[事件内容]")
    lines.append("物品状态：物品名：持有者[旧→新]；位置[旧→新]")
    lines.append("环境状态：时间[变化]；地点[变化]；氛围[变化]")

    return "\n".join(lines)


def get_batch_generate_queue(project_id: str) -> list:
    """
    获取批量生成的队列(按章节/节顺序)

    Returns:
        [(chapter_id, section_id), ...] 列表
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    queue = []

    for ch in sorted(project['chapters'].values(), key=lambda x: x.get('order', 0)):
        if ch.get('outlineStatus') != 'confirmed':
            continue  # 跳过未确认大纲的章节

        sections = ch.get('sections', {})
        for sec in sorted(sections.values(), key=lambda x: x.get('order', 0)):
            if sec.get('contentStatus') in ['pending', 'generating', 'regenerating', 'failed']:
                queue.append((ch['id'], sec['id']))

    return queue


def import_project(data: dict) -> dict:
    """
    导入项目,支持 v1.0 和 v1.1 格式

    v1.0 格式:chapters 只有一级结构,content 在 chapters 中
    v1.1 格式:chapters 有 sections 二级结构
    """
    # 检测格式并迁移
    chapters = data.get('chapters')
    if isinstance(chapters, dict):
        for ch in chapters.values():
            if not isinstance(ch, dict):
                continue
            # v1.0 迁移检测:如果章节有 content 但没有 sections,说明是 v1.0
            if 'sections' not in ch and (ch.get('content') or ch.get('synopsis')):
                ch['sections'] = {
                    "1": {
                        "id": "1",
                        "title": ch.get('title', '第1节'),
                        "outline": ch.get('outline', '') or ch.get('synopsis', ''),
                        "content": ch.get('content', ''),
                        "contentStatus": 'done' if ch.get('content') else 'pending',
                        "wordCount": len(ch.get('content', '')),
                        "order": 1
                    }
                }

    return data


# ==================== 重置章节状态 ====================

def reset_all_chapters_status(project_id: str) -> None:
    """
    重置所有章节的状态(用于强制重新生成)
    注意:不清空已有内容,只重置状态标志
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    for chapter in project['chapters'].values():
        # outlineStatus 只在非confirmed时重置，保护已确认的大纲不被覆盖
        if chapter.get('outlineStatus') != 'confirmed':
            chapter['outlineStatus'] = 'editing'
        chapter['contentStatus'] = 'pending'
        # 只重置sections的状态,不清空已有内容
        if 'sections' in chapter:
            for section in chapter['sections'].values():
                section['contentStatus'] = 'pending'
                # 不再清空 section['content']

    _save_project_novel(project_id, project)
    logger.info(f"已重置项目 {project_id} 的所有章节状态(保留内容)")


def clear_all_content(project_id: str) -> int:
    """
    清空项目所有章节的正文内容（不清空大纲、标题）

    Args:
        project_id: 项目 ID

    Returns:
        被清空的章节数量
    """
    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    cleared = 0
    for chapter in project['chapters'].values():
        changed = False
        # 清空章节级正文
        if chapter.get('content'):
            chapter['content'] = ''
            changed = True
        # 清空 sections 中的正文
        if 'sections' in chapter:
            for section in chapter['sections'].values():
                if section.get('content'):
                    section['content'] = ''
                    section['contentStatus'] = 'empty'
                    section['wordCount'] = 0
                    changed = True
        if changed:
            chapter['contentStatus'] = 'empty'
            cleared += 1

    if cleared > 0:
        _save_project_novel(project_id, project)

    logger.info(f"清空项目 {project_id} 的正文内容，共 {cleared} 章")
    return cleared



# ==================== 分批生成章节大纲(带上下文承接) ====================

def batch_generate_chapter_outlines(project_id: str, model_service_info: dict,
                                    progress_callback=None) -> dict:
    """
    分批生成章节大纲,每批10章,自动承接上文

    流程:
    1. 找出所有待生成大纲的章节(outlineStatus != confirmed)
    2. 按顺序每10章一批
    3. 每批提示词都包含:全局设定 + 已有章节的大纲 + 本批要生成的大纲要求

    Args:
        project_id: 项目 ID
        model_service_info: 模型服务信息
        progress_callback: 进度回调 callback(step, message, progress)

    Returns:
        生成结果统计
    """
    from services import model_service
    import re
    import json

    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    BATCH_SIZE = 10  # 每批生成10章

    # 找出所有待生成大纲的章节(按顺序)
    # 条件：大纲未确认 AND 没有现有大纲（避免覆盖用户已编辑的大纲）
    chapters = sorted([
        ch for ch in project['chapters'].values()
        if ch.get('outlineStatus') != 'confirmed' and not ch.get('outline')
    ], key=lambda x: x.get('order', 0))

    if not chapters:
        logger.info(f"项目 {project_id} 所有章节已有大纲或已确认,跳过大纲生成")
        return {"batches": 0, "chapters_generated": 0, "errors": []}

    total = len(chapters)
    total_batches = (total + BATCH_SIZE - 1) // BATCH_SIZE

    results = {
        "batches": total_batches,
        "chapters_generated": 0,
        "errors": []
    }

    # 已生成的大纲累积(用于下文承接)
    previous_outlines = []

    for batch_idx in range(total_batches):
        batch_start = batch_idx * BATCH_SIZE
        batch_end = min(batch_start + BATCH_SIZE, total)
        batch_chapters = chapters[batch_start:batch_end]

        start_chapter = batch_chapters[0].get('order', batch_start + 1)
        end_chapter = batch_chapters[-1].get('order', batch_end)

        if progress_callback:
            progress_callback("batch_outline",
                f"批次{batch_idx+1}/{total_batches}:生成第{start_chapter}-{end_chapter}章大纲...",
                (batch_idx / total_batches) * 100)

        # 构建本批的大纲生成提示词
        system_prompt, user_prompt = _build_batch_outline_prompt(
            project, batch_chapters, start_chapter, end_chapter,
            total, previous_outlines
        )

        # 调用模型
        try:
            result = model_service.generate(
                user_prompt, model_service_info,
                temperature=0.5, top_p=0.85, max_tokens=15000,
                system=system_prompt
            )

            # 解析结果
            outlines_data = _parse_batch_outline_result(result)

            if outlines_data:
                updated_count = 0
                # 更新章节大纲
                for outline_item in outlines_data:
                    ch_num = outline_item.get('chapter')
                    ch_outline = outline_item.get('outline', '')
                    ch_title = outline_item.get('title', '')

                    # 找到对应章节(order是整数,ch_num可能是字符串或整数,统一转为整数比较)
                    try:
                        ch_num_int = int(ch_num)
                    except (ValueError, TypeError):
                        logger.warning(f"批次{batch_idx+1}无法解析章节号: {ch_num}")
                        continue

                    # 遍历找到对应章节
                    target_ch = None
                    for ch in project['chapters'].values():
                        if ch.get('order') == ch_num_int:
                            target_ch = ch
                            break

                    if target_ch is None:
                        logger.warning(f"批次{batch_idx+1}未找到章节 {ch_num_int}")
                        continue

                    target_ch['outline'] = ch_outline
                    target_ch['outlineStatus'] = 'editing'  # 批量生成后默认不确认，等待用户审核
                    if ch_title:
                        target_ch['title'] = ch_title
                    # 累积到previous_outlines
                    previous_outlines.append({
                        'chapter': ch_num_int,
                        'title': target_ch.get('title', f'第{ch_num_int}章'),
                        'outline': ch_outline
                    })
                    updated_count += 1
                    results['chapters_generated'] += 1

                # 保存进度
                _save_project_novel(project_id, project)
                logger.info(f"批次{batch_idx+1}/{total_batches}完成:更新{updated_count}章大纲,原始解析{len(outlines_data)}条")

                # 如果更新数量少于本批章节数,记录警告
                batch_size = len(batch_chapters)
                if updated_count < batch_size:
                    logger.warning(f"批次{batch_idx+1}更新数量({updated_count})少于本批章节数({batch_size})")
            else:
                results['errors'].append(f"批次{batch_idx+1}解析失败")

        except Exception as e:
            logger.error(f"批次{batch_idx+1}生成失败:{e}")
            results['errors'].append(f"批次{batch_idx+1}:{str(e)}")

    if progress_callback:
        progress_callback("batch_outline", f"大纲生成完成!共{results['chapters_generated']}章", 100)

    return results


def _build_batch_outline_prompt(project: dict, batch_chapters: list,
                                 start_chapter: int, end_chapter: int,
                                 total_chapters: int,
                                 previous_outlines: list) -> tuple:
    """
    构建分批生成大纲的提示词(System Prompt + User Prompt分层结构)
    """
    style = project.get('style', '无特定风格')
    system_prompt = f"""小说作家。你是专业的小说大纲策划师。

Role: 专业小说大纲策划师
Writing Style: {style}
Core Task: 根据小说全局设定和已有章节大纲,规划指定批次的新章节大纲
Constraints:
- 严格承接前文大纲的剧情走向和人物命运
- 每章大纲300-500字
- 每章大纲必须包含:章节主题、情节发展、关键事件、人物互动
- 输出格式:严格JSON数组,不要任何前缀后缀解释"""

    # ==========================================
    # 【前情提要】前几章正文内容（当有正文时优先展示）
    # ==========================================
    all_chapters = sorted(project.get('chapters', {}).values(), key=lambda x: x.get('order', 0))
    qianqing_lines = []
    prev_chapters_found = False
    for ch in all_chapters:
        ch_order = ch.get('order', 0)
        if ch_order >= start_chapter:
            break
        prev_chapters_found = True
        # 收集该章所有节的正文
        sections = sorted(ch.get('sections', {}).values(), key=lambda x: x.get('order', 0))
        chapter_content_parts = []
        for sec in sections:
            if sec.get('content'):
                chapter_content_parts.append(sec.get('content', '')[:1000])
        if chapter_content_parts:
            combined = '\n'.join(chapter_content_parts)
            qianqing_lines.append(f"第{ch_order}章「{ch.get('title', '未命名')}」正文：\n{combined[:800]}")
        elif ch.get('outline'):
            qianqing_lines.append(f"第{ch_order}章「{ch.get('title', '未命名')}」大纲：\n{ch.get('outline', '')[:300]}")

    qianqing_text = ""
    if qianqing_lines:
        qianqing_text = "【前情提要】（前几章正文/大纲，生成时请严格承接）\n" + "\n\n".join(qianqing_lines)
    elif not prev_chapters_found and previous_outlines == []:
        # 首批生成、毫无前序 → 展示本批章节已有的简略大纲作为全局连贯参考
        batch_outlines = []
        for ch in batch_chapters:
            order = ch.get('order', 0)
            outline = ch.get('outline') or ch.get('synopsis') or ''
            if outline:
                batch_outlines.append(f"第{order}章「{ch.get('title', '未命名')}」已有大纲：\n{outline[:200]}")
        if batch_outlines:
            qianqing_text = "【前情提要】（首批生成，展示全部已有大纲以确保全局连贯）\n" + "\n\n".join(batch_outlines)
    # ==========================================

    # 已确认的章节(全局设定)
    confirmed_outlines_text = ""
    for po in previous_outlines:
        confirmed_outlines_text += f"第{po['chapter']}章《{po['title']}》：\n{po['outline']}\n\n"

    if not confirmed_outlines_text:
        confirmed_outlines_text = "(暂无已生成章节,从头开始规划)"

    # 本批章节信息
    batch_chapters_text = ""
    for ch in batch_chapters:
        ch_title = ch.get('title', f"第{ch.get('order')}章")
        batch_chapters_text += f"- 第{ch.get('order')}章:{ch_title}\n"

    # 注入世界状态
    world_state_block = ""
    try:
        from services.world_state_service import get_world_state, build_world_state_prompt_block
        state = get_world_state(project.get('id'))
        if state:
            world_state_block = build_world_state_prompt_block(state, start_chapter)
    except Exception:
        pass

    user_prompt = f"""【小说基本信息】
标题:{project.get('title', '未命名')}
写作风格:{project.get('style') or '无特定风格'}
背景设定:{project.get('world', '未设定')}
主线剧情:{project.get('plot', '未设定')}
登场人物:{project.get('chars', '未设定')}

{world_state_block}

{qianqing_text}

【已有章节大纲】(请严格承接以下剧情走向)
{confirmed_outlines_text}

【本次生成任务】
总章节数:{total_chapters}章
本次生成范围:第{start_chapter}章 ~ 第{end_chapter}章(共{end_chapter - start_chapter + 1}章)
本次待生成章节:
{batch_chapters_text}

请为以上章节生成详细大纲,严格承接上文剧情走向。每章大纲300-500字,包含:
- 章节主题
- 情节发展脉络
- 关键事件和转折点
- 人物互动

输出格式(严格JSON数组,不要前缀后缀):
{{"outlines": [
  {{"chapter": {start_chapter}, "title": "章节标题", "outline": "大纲内容..."}},
  ...
]}}"""

    return system_prompt, user_prompt


def _parse_batch_outline_result(result: str) -> list:
    """解析分批大纲生成结果"""
    import re
    import json

    # 清理输出
    cleaned = result.strip()
    cleaned = re.sub(r'^```json\s*', '', cleaned)
    cleaned = re.sub(r'^```\s*$', '', cleaned)
    cleaned = re.sub(r'<\|channel\|>[^<]*<\|channel\]|<[^>]+>', '', cleaned)

    outlines_data = None

    # 方法1: 尝试完整解析
    try:
        data = json.loads(cleaned)
        if "outlines" in data:
            outlines_data = data["outlines"]
        elif isinstance(data, list):
            outlines_data = data
    except json.JSONDecodeError:
        pass

    # 方法2: 提取数组
    if not outlines_data:
        json_match = re.search(r'\[\s*\{[\s\S]*?\}\s*\]', cleaned)
        if json_match:
            try:
                outlines_data = json.loads(json_match.group())
            except:
                pass

    # 方法3: 提取{"outlines":[...]}
    if not outlines_data:
        obj_match = re.search(r'\{\s*"outlines"\s*:\s*\[[\s\S]*?\]\s*\}', cleaned)
        if obj_match:
            try:
                obj = json.loads(obj_match.group())
                outlines_data = obj.get("outlines", [])
            except:
                pass

    return outlines_data or []


# ==================== 一键生成所有内容 ====================

def batch_generate_all_content(project_id: str, model_service_info: dict,
                                target_word_count: int = 3000,
                                section_word_count: int = 1500,
                                progress_callback=None,
                                force_rewrite: bool = False) -> dict:
    """
    一键生成所有内容:批量生成大纲 → 拆分节 → 生成节摘要 → 生成节正文
    支持断点续传:已完成的章节/节会被跳过

    Args:
        project_id: 项目 ID
        model_service_info: 模型服务信息
        target_word_count: 每章目标字数
        section_word_count: 每节目标字数
        progress_callback: 进度回调函数 callback(step, message, progress)
        force_rewrite: 如果为True,则重新生成所有内容;如果为False,则跳过已完成的

    Returns:
        生成结果统计
    """
    from services import model_service
    import time

    _validate_project_id(project_id)
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    results = {
        "chapters_outline_generated": 0,
        "chapters_splitted": 0,
        "sections_outline_generated": 0,
        "sections_content_generated": 0,
        "total_words": 0,
        "errors": []
    }

    chapters = sorted(project['chapters'].values(), key=lambda x: x.get('order', 0))
    total_chapters = len(chapters)

    # ========== 步骤0:分批生成章节大纲(带上下文承接)==========
    if progress_callback:
        progress_callback("batch_outline", "开始分批生成章节大纲...", 0)

    outline_results = batch_generate_chapter_outlines(
        project_id, model_service_info, progress_callback
    )
    results["chapters_outline_generated"] = outline_results.get("chapters_generated", 0)
    results["errors"].extend(outline_results.get("errors", []))

    # 重新加载最新数据
    project = get_project(project_id)
    chapters = sorted(project['chapters'].values(), key=lambda x: x.get('order', 0))

    # ========== 主循环:拆分节 → 生成节摘要 → 生成节正文 ==========
    for idx, chapter in enumerate(chapters):
        # 每次循环开始时检查停止标志
        if is_batch_generate_stopped():
            logger.info(f"检测到停止标志,中断批量生成,已处理到第{idx}章")
            raise BatchGenerateStoppedException(f"批量生成被用户停止,已处理到第{idx + 1}章")

        chapter_id = str(chapter["id"])
        chapter_order = chapter.get("order", idx + 1)

        try:
            # 报告进度
            if progress_callback:
                progress_callback("outline", f"处理第{chapter_order}章...", (idx / total_chapters) * 100)

            logger.info(f"开始处理第{chapter_order}章 (idx={idx}/{total_chapters})")

            # ========== 步骤2:拆分章节为节 ==========
            # 检查是否需要拆分:sections不存在,或者sections存在但全部没有outline
            sections = chapter.get("sections", {})
            needs_split = not sections or all(not s.get("outline") for s in sections.values())

            # 检查是否所有节都已有正文(用于跳过整个章节)
            all_sections_done = sections and all(s.get("contentStatus") == "done" for s in sections.values())

            if all_sections_done and not force_rewrite:
                logger.info(f"第{chapter_order}章已完成,跳过")
                chapter['contentStatus'] = 'done'
                _save_project_novel(project_id, project)
                if progress_callback:
                    progress_callback("done", f"第{chapter_order}章已完成(跳过)", ((idx + 1) / total_chapters) * 100)
                continue

            if needs_split:
                if progress_callback:
                    progress_callback("split", f"第{chapter_order}章:拆分节中...", None)
                try:
                    split_result = split_chapter_into_sections(
                        project_id, chapter_id,
                        target_word_count=chapter.get("wordCount", target_word_count) or target_word_count,
                        section_word_count=section_word_count
                    )
                    if progress_callback:
                        progress_callback("split", f"第{chapter_order}章:拆分完成 {split_result.get('sectionCount', 0)} 节", None)
                    results["chapters_splitted"] += 1
                    # 重新加载最新数据
                    project = get_project(project_id)
                    chapter = project["chapters"][chapter_id]
                except Exception as e:
                    logger.error(f"拆分第{chapter_order}章失败:{e}")
                    results["errors"].append(f"第{chapter_order}章拆分:{str(e)}")
                    continue  # 跳过此章节,继续处理下一个
            else:
                logger.info(f"第{chapter_order}章无需拆分(已有 {len(sections)} 节)")
                # 读取最新的章节数据
                project = get_project(project_id)
                chapter = project["chapters"][chapter_id]

            # ========== 步骤3:生成节摘要 ==========
            # 重新获取最新的章节数据(拆分可能新增了sections)
            project = get_project(project_id)
            chapter = project["chapters"][chapter_id]
            sections = chapter.get("sections", {})

            # 检查是否需要生成节摘要(force_rewrite时重新生成)
            needs_section_outlines = force_rewrite or any(not s.get("sectionOutlineGenerated") for s in sections.values())

            if sections and needs_section_outlines:
                pending_sections = list(sections.values())
                if pending_sections:
                    if progress_callback:
                        progress_callback("section_outline", f"第{chapter_order}章:生成 {len(pending_sections)} 节摘要...", None)
                    try:
                        generate_section_outlines(
                            project_id, chapter_id,
                            target_word_count=chapter.get("wordCount", target_word_count) or target_word_count,
                            section_word_count=section_word_count,
                            model_service_info=model_service_info
                        )
                        results["sections_outline_generated"] += len(pending_sections)
                        # 标记节摘要已生成
                        project = get_project(project_id)
                        chapter = project["chapters"][chapter_id]
                        for sec in chapter.get("sections", {}).values():
                            sec["sectionOutlineGenerated"] = True
                        _save_project_novel(project_id, project)
                    except Exception as e:
                        logger.error(f"生成第{chapter_order}章节摘要失败:{e}")
                        results["errors"].append(f"第{chapter_order}节摘要:{str(e)}")
            else:
                logger.info(f"第{chapter_order}章节摘要已生成,跳过")

            # ========== 步骤4:生成节正文 ==========
            project = get_project(project_id)
            chapter = project["chapters"][chapter_id]
            sections = chapter.get("sections", {})

            for sec in sorted(sections.values(), key=lambda x: x.get("order", 0)):
                # 每节生成前检查停止标志
                if is_batch_generate_stopped():
                    logger.info(f"检测到停止标志,中断批量生成,已处理到第{chapter_order}章第{sec.get('order')}节")
                    raise BatchGenerateStoppedException(f"批量生成被用户停止,已处理到第{chapter_order}章第{sec.get('order')}节")

                # 跳过已完成的节
                if sec.get("contentStatus") == "done" and not force_rewrite:
                    logger.info(f"  第{chapter_order}章第{sec.get('order')}节已有正文,跳过")
                    continue

                section_title = sec.get("title", f"第{sec.get('order')}节")
                if progress_callback:
                    progress_callback("content", f"第{chapter_order}章 {section_title}:生成正文...", None)

                try:
                    sec_result = generate_section_content(
                        project_id, chapter_id, str(sec["id"]),
                        model_service_info
                    )
                    # generate_section_content 内部已保存,这里重新加载确保后续保存用最新数据
                    project = get_project(project_id)
                    chapter = project["chapters"][chapter_id]
                    sections = chapter.get("sections", {})
                    content = sec_result.get("content", "")
                    results["sections_content_generated"] += 1
                    results["total_words"] += len(content)
                    logger.info(f"  第{chapter_order}章第{sec.get('order')}节生成完成,{len(content)}字")
                except Exception as e:
                    logger.error(f"生成第{chapter_order}章第{sec.get('order')}节正文失败:{e}")
                    results["errors"].append(f"第{chapter_order}章{section_title}正文:{str(e)}")

            # 所有节生成完后,更新章节状态为已完成
            chapter['contentStatus'] = 'done'
            _save_project_novel(project_id, project)

            if progress_callback:
                progress_callback("done", f"第{chapter_order}章完成", ((idx + 1) / total_chapters) * 100)

            # 强制保存进度
            logger.info(f"第{chapter_order}章处理完成")

        except BatchGenerateStoppedException:
            # 用户点了停止 —— 必须往上抛,不能当成普通错误吞掉,
            # 否则前端会收到"生成完成"的假消息
            raise
        except Exception as e:
            logger.error(f"处理第{chapter_order}章时发生错误:{e}")
            results["errors"].append(f"第{chapter_order}章:{str(e)}")
            # 继续处理下一章,不要中断整个流程
            continue

    return results



def _save_project_novel(project_id: str, project: dict) -> None:
    """保存项目数据"""
    novel_json_path = _get_novel_json_path(project_id)
    with open(novel_json_path, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)
