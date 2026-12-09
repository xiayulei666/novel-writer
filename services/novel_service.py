"""
小说项目管理服务
Hermès 原始函数 + NovelService 类封装
"""
import os
import json
import time
import shutil
import logging
from typing import Optional

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 数据目录可用环境变量 NOVEL_DATA_DIR 覆盖(README 里就是这么写的,原来没生效)
DATA_DIR = os.environ.get('NOVEL_DATA_DIR') or os.path.join(BASE_DIR, 'data', 'projects')

# 章节数上限,防止一次请求创建上万章把磁盘写满
MAX_TARGET_CHAPTERS = 2000


def _validate_project_id(project_id: str) -> None:
    """校验项目 ID，防止路径遍历"""
    if not project_id or not isinstance(project_id, str):
        raise ValueError("项目 ID 无效")
    if ".." in project_id or "/" in project_id or "\\" in project_id:
        raise ValueError("项目 ID 包含非法字符")


def _validate_chapter_count(value) -> int:
    """校验章节数,返回合法整数"""
    try:
        count = int(value)
    except (TypeError, ValueError):
        raise ValueError("章节数必须是整数")
    if count < 1:
        raise ValueError("章节数至少为 1")
    if count > MAX_TARGET_CHAPTERS:
        raise ValueError(f"章节数不能超过 {MAX_TARGET_CHAPTERS}")
    return count


def _get_project_dir(project_id: str) -> str:
    _validate_project_id(project_id)
    return os.path.join(DATA_DIR, project_id)


def _get_novel_json_path(project_id: str) -> str:
    return os.path.join(_get_project_dir(project_id), 'novel.json')


def _get_chapters_dir(project_id: str) -> str:
    return os.path.join(_get_project_dir(project_id), 'chapters')


def _chapter_filename(chapter_order: int, title: str) -> str:
    # 限制文件名长度，Linux 最大 255 字节
    MAX_TITLE_LEN = 50
    safe = title.replace('/', '_').replace('\\', '_').replace(':', '：')
    if len(safe) > MAX_TITLE_LEN:
        safe = safe[:MAX_TITLE_LEN] + '...'
    return f"{chapter_order:03d}_{safe}.txt"


def _safe_chapter_title(chapter_order: int, raw_title: str) -> str:
    """
    从章节标题提取用于文件名的部分。
    标题里可能带着 "标题:大纲内容" 这种冒号分隔的尾巴,只取冒号前的部分。
    读写正文文件必须用同一个函数,否则文件名前后对不上,内容就"丢了"。
    """
    if not raw_title:
        return f"第{chapter_order}章"
    main_title = raw_title.split(":")[0]
    if len(main_title) > 50:
        main_title = main_title[:50] + '...'
    return main_title


def _ensure_dirs(project_id: str) -> None:
    os.makedirs(_get_chapters_dir(project_id), exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)


def _generate_project_id() -> str:
    """生成项目 ID(毫秒时间戳,冲突时自动顺延)"""
    base = int(time.time() * 1000)
    candidate = base
    while os.path.exists(os.path.join(DATA_DIR, str(candidate))):
        candidate += 1
    return str(candidate)


# ==================== 函数式接口（Hermès 原始） ====================

def create_project(data: dict) -> dict:
    """创建新项目"""
    project_id = _generate_project_id()
    _ensure_dirs(project_id)

    title = data.get('title', '')
    target_chapters = _validate_chapter_count(data.get('targetChapters', 5))

    chapters = {}
    for i in range(1, target_chapters + 1):
        chapters[str(i)] = {
            "id": str(i),
            "title": f"第{i}章",
            "order": i,
            "outlineStatus": "pending",
            "contentStatus": "empty",
            "wordCount": None,
            "synopsis": "", "plot": "", "characters": "", "goal": "", "content": ""
        }

    project = {
        "id": project_id,
        "title": title,
        "totalWords": data.get('totalWords'),
        "perChapterWords": data.get('perChapterWords'),
        "targetChapters": target_chapters,
        "style": data.get('style', ''),
        "world": data.get('world', ''),
        "plot": data.get('plot', ''),
        "chars": data.get('chars', ''),
        "items": data.get('items', ''),
        "ordinary_items": data.get('ordinary_items', ''),
        "chapters": chapters
    }

    with open(_get_novel_json_path(project_id), 'w', encoding='utf-8') as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"创建项目: {title} ({project_id})")
    return project


def list_projects() -> list[dict]:
    """列出所有项目"""
    if not os.path.exists(DATA_DIR):
        return []
    result = []
    for pid in os.listdir(DATA_DIR):
        try:
            path = _get_novel_json_path(pid)
            if not os.path.isfile(path):
                continue
            with open(path, 'r', encoding='utf-8') as f:
                p = json.load(f)
        except (ValueError, OSError, json.JSONDecodeError) as e:
            # 目录里混进了非法目录名或坏文件,跳过即可,不能整个列表接口挂掉
            logger.warning(f"跳过无效项目 {pid}: {e}")
            continue
        summary = {k: v for k, v in p.items() if k != 'chapters'}
        result.append(summary)
    return result


def get_project(project_id: str) -> Optional[dict]:
    """获取项目详情"""
    path = _get_novel_json_path(project_id)
    if not os.path.isfile(path):
        return None
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def update_project(project_id: str, data: dict) -> Optional[dict]:
    """更新项目配置"""
    project = get_project(project_id)
    if not project:
        return None

    # 同步更新 targetChapters：自动增删章节
    if 'targetChapters' in data:
        new_target = _validate_chapter_count(data['targetChapters'])
        old_target = len(project['chapters'])

        if new_target > old_target:
            # 增加章节
            for i in range(old_target + 1, new_target + 1):
                ch_id = str(i)
                project['chapters'][ch_id] = {
                    "id": ch_id,
                    "title": f"第{i}章",
                    "order": i,
                    "outlineStatus": "pending",
                    "contentStatus": "empty",
                    "wordCount": None,
                    "synopsis": "", "plot": "", "characters": "", "goal": "", "content": ""
                }
            logger.info(f"项目 {project_id} 增加章节: {old_target} → {new_target}")

        elif new_target < old_target:
            # 删除多余章节
            for i in range(new_target + 1, old_target + 1):
                ch_id = str(i)
                if ch_id in project['chapters']:
                    # 删除章节文件（用 _safe_chapter_title 截断,和读取时保持一致）
                    ch = project['chapters'][ch_id]
                    ch_path = os.path.join(
                        _get_chapters_dir(project_id),
                        _chapter_filename(ch['order'], _safe_chapter_title(ch['order'], ch.get('title', '')))
                    )
                    if os.path.exists(ch_path):
                        os.remove(ch_path)
                    del project['chapters'][ch_id]
            logger.info(f"项目 {project_id} 删除章节: {old_target} → {new_target}")

        project['targetChapters'] = new_target

    # 更新其他字段
    for key in ['title', 'totalWords', 'perChapterWords',
                   'style', 'world', 'plot', 'chars', 'items', 'ordinary_items']:
        if key in data and key != 'targetChapters':
            project[key] = data[key]

    with open(_get_novel_json_path(project_id), 'w', encoding='utf-8') as f:
        json.dump(project, f, ensure_ascii=False, indent=2)
    return project


def delete_project(project_id: str) -> bool:
    """删除项目"""
    path = _get_project_dir(project_id)
    if os.path.exists(path):
        shutil.rmtree(path)
        logger.info(f"删除项目: {project_id}")
        return True
    return False



# ==================== 项目导入导出 ====================

def export_project(project_id: str) -> dict:
    """
    导出项目为 zip 文件
    
    Returns:
        包含 zip 文件路径和文件名的字典
    """
    import zipfile
    import tempfile
    
    _validate_project_id(project_id)
    project_dir = _get_project_dir(project_id)
    if not os.path.exists(project_dir):
        raise ValueError(f"项目不存在: {project_id}")
    
    project = get_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")
    
    # 创建临时zip文件
    temp_fd, temp_path = tempfile.mkstemp(suffix='.zip')
    os.close(temp_fd)
    
    project_title = project.get('title', '未知项目').replace('/', '_').replace('\\', '_')
    zip_filename = f"{project_title}_{project_id}.zip"
    
    with zipfile.ZipFile(temp_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        # 添加 novel.json
        novel_json_path = _get_novel_json_path(project_id)
        if os.path.exists(novel_json_path):
            zf.write(novel_json_path, 'novel.json')
        
        # 添加 chapters 目录
        chapters_dir = _get_chapters_dir(project_id)
        if os.path.exists(chapters_dir):
            for fname in os.listdir(chapters_dir):
                fpath = os.path.join(chapters_dir, fname)
                if os.path.isfile(fpath):
                    zf.write(fpath, f'chapters/{fname}')
    
    logger.info(f"导出项目 {project_id}: {zip_filename}")
    return {
        "path": temp_path,
        "filename": zip_filename,
        "project_title": project.get('title', '未知'),
        "project_id": project_id
    }


def _safe_extract_zip(zf, dest_dir: str) -> None:
    """
    安全解压 zip —— 防止 Zip Slip。
    恶意 zip 里的成员名可以是 ../../etc/passwd,extractall 会直接写到目标目录外面。
    """
    dest_real = os.path.realpath(dest_dir)
    for member in zf.infolist():
        name = member.filename
        if not name or name.startswith('/') or os.path.isabs(name):
            raise ValueError(f"压缩包包含非法路径: {name}")
        # Windows 盘符形式(如 C:\\xxx)
        if len(name) > 1 and name[1] == ':':
            raise ValueError(f"压缩包包含非法路径: {name}")
        target = os.path.realpath(os.path.join(dest_real, name))
        if target != dest_real and not target.startswith(dest_real + os.sep):
            raise ValueError(f"压缩包包含非法路径: {name}")
        if member.is_dir():
            os.makedirs(target, exist_ok=True)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zf.open(member) as src, open(target, 'wb') as out:
            shutil.copyfileobj(src, out)


def import_project(zip_path: str) -> dict:
    """
    从 zip 文件导入项目

    Args:
        zip_path: zip 文件路径

    Returns:
        新项目的信息
    """
    import zipfile
    import tempfile

    if not os.path.exists(zip_path):
        raise ValueError(f"文件不存在: {zip_path}")

    # 验证zip文件
    try:
        with zipfile.ZipFile(zip_path, 'r') as zf:
            if 'novel.json' not in zf.namelist():
                raise ValueError("无效的项目文件：缺少 novel.json")
    except zipfile.BadZipFile:
        raise ValueError("无效的 zip 文件")

    # 解压到临时目录
    temp_dir = tempfile.mkdtemp()

    try:
        with zipfile.ZipFile(zip_path, 'r') as zf:
            _safe_extract_zip(zf, temp_dir)

        # 读取并解析 novel.json
        novel_json_file = os.path.join(temp_dir, 'novel.json')
        with open(novel_json_file, 'r', encoding='utf-8') as f:
            imported_project = json.load(f)

        if not isinstance(imported_project, dict):
            raise ValueError("无效的项目文件：novel.json 格式错误")

        # 生成新项目ID
        new_project_id = _generate_project_id()

        # 创建新项目目录
        new_project_dir = _get_project_dir(new_project_id)
        os.makedirs(new_project_dir, exist_ok=True)
        os.makedirs(_get_chapters_dir(new_project_id), exist_ok=True)

        # 更新项目ID
        imported_project['id'] = new_project_id

        # 处理章节：如果导入的章节内容文件存在，复制到新位置
        imported_chapters_dir = os.path.join(temp_dir, 'chapters')
        if os.path.exists(imported_chapters_dir):
            for fname in os.listdir(imported_chapters_dir):
                src = os.path.join(imported_chapters_dir, fname)
                if os.path.isfile(src):
                    dst = os.path.join(_get_chapters_dir(new_project_id), fname)
                    shutil.copy2(src, dst)

        # 保存新的 novel.json
        novel_json_path = _get_novel_json_path(new_project_id)
        with open(novel_json_path, 'w', encoding='utf-8') as f:
            json.dump(imported_project, f, ensure_ascii=False, indent=2)
        
        logger.info(f"导入项目: {imported_project.get('title')} -> {new_project_id}")

        return {
            "id": new_project_id,
            "title": imported_project.get('title', '未知'),
            "targetChapters": imported_project.get('targetChapters', 0),
            "message": "导入成功"
        }

    finally:
        # 清理临时目录
        shutil.rmtree(temp_dir, ignore_errors=True)


def import_project_data(project_data: dict) -> dict:
    """
    从内存中的项目数据导入项目(JSON 提交方式)

    Args:
        project_data: 项目数据字典

    Returns:
        新项目的信息
    """
    if not isinstance(project_data, dict):
        raise ValueError("项目数据必须是对象")

    project_id = _generate_project_id()
    _ensure_dirs(project_id)

    project = dict(project_data)
    project['id'] = project_id
    project.setdefault('title', '未命名')
    project.setdefault('chapters', {})

    chapters = project['chapters']
    if not isinstance(chapters, dict):
        raise ValueError("项目数据格式错误：chapters 必须是对象")
    project['targetChapters'] = len(chapters)

    with open(_get_novel_json_path(project_id), 'w', encoding='utf-8') as f:
        json.dump(project, f, ensure_ascii=False, indent=2)

    logger.info(f"导入项目数据: {project.get('title')} -> {project_id}")

    return {
        "id": project_id,
        "title": project.get('title', '未知'),
        "targetChapters": project['targetChapters'],
        "message": "导入成功"
    }
