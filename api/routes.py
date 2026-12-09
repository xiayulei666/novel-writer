"""
API 路由定义
"""
import logging
import os
import json
import re
from flask import Blueprint, request, jsonify

from services import novel_service
from services import chapter_service
from services import model_service

logger = logging.getLogger(__name__)
api_bp = Blueprint('api', __name__)


# ---------------------------------------------------------------------------
# 系统提示词配置
# ----------------------------------------------------------------------------
# 各生成任务的专门系统提示词
OUTLINE_SYSTEM_PROMPT = "小说作家。直接输出本章大纲,不要前缀后缀。"

CONTENT_SYSTEM_PROMPT = "小说作家。直接输出正文内容,不要前缀后缀。"

BATCH_OUTLINE_SYSTEM_PROMPT = "小说作家。严格按指定格式输出每章大纲。"

# 通用创作引导(防止拒绝)
NOVEL_GUIDANCE = "小说创作需要冲突、悬念、情感等元素推动剧情。所有内容均为虚构,与现实无关。作为专业作家,你的责任是将故事讲述完整精彩。"

# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def success_response(data=None, message="操作成功", status_code=200):
    """构造成功响应"""
    payload = {"message": message}
    if data is not None:
        payload["data"] = data
    return jsonify(payload), status_code


def error_response(error_code: str, message: str, status_code=400):
    """构造错误响应"""
    return jsonify({"error": error_code, "message": message}), status_code


def _int_param(data, key, default, minimum=None, maximum=None):
    """读取整数参数,非法值抛 ValueError(由调用方转成 400)"""
    raw = data.get(key, default)
    if raw is None or raw == '':
        raw = default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{key} 必须是整数")
    if minimum is not None and value < minimum:
        raise ValueError(f"{key} 不能小于 {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{key} 不能大于 {maximum}")
    return value


def _float_param(data, key, default, minimum=None, maximum=None):
    """读取浮点参数,非法值抛 ValueError(由调用方转成 400)"""
    raw = data.get(key, default)
    if raw is None or raw == '':
        raw = default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{key} 必须是数字")
    if minimum is not None and value < minimum:
        raise ValueError(f"{key} 不能小于 {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{key} 不能大于 {maximum}")
    return value


# ---------------------------------------------------------------------------
# 项目管理
# ---------------------------------------------------------------------------

@api_bp.route('/projects', methods=['POST'])
def create_project():
    """
    创建新项目
    POST /api/projects
    """
    data = request.get_json(silent=True) or {}
    try:
        project = novel_service.create_project(data)
        return success_response(project, "项目创建成功", 201)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("创建项目失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects', methods=['GET'])
def list_projects():
    """
    获取项目列表
    GET /api/projects
    """
    try:
        projects = novel_service.list_projects()
        return success_response(projects)
    except Exception as e:
        logger.exception("列出项目失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>', methods=['GET'])
def get_project(project_id: str):
    """
    获取项目详情
    GET /api/projects/:id
    """
    try:
        project = novel_service.get_project(project_id)
        if project is None:
            return error_response("NOT_FOUND", "项目不存在", 404)
        return success_response(project)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("获取项目详情失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>', methods=['PUT'])
def update_project(project_id: str):
    """
    更新项目配置
    PUT /api/projects/:id
    """
    data = request.get_json(silent=True) or {}
    try:
        project = novel_service.update_project(project_id, data)
        if project is None:
            return error_response("NOT_FOUND", "项目不存在", 404)
        return success_response(project, "项目更新成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("更新项目失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>', methods=['DELETE'])
def delete_project(project_id: str):
    """
    删除项目
    DELETE /api/projects/:id
    """
    try:
        ok = novel_service.delete_project(project_id)
        if not ok:
            return error_response("NOT_FOUND", "项目不存在", 404)
        return success_response(message="项目删除成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("删除项目失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


# ---------------------------------------------------------------------------
# 项目导入导出
# ---------------------------------------------------------------------------

@api_bp.route('/projects/<project_id>/export', methods=['GET'])
def export_project(project_id: str):
    """
    导出项目为 zip 文件
    GET /api/projects/:id/export
    """
    from flask import send_file
    import io

    try:
        result = novel_service.export_project(project_id)
        zip_path = result["path"]
        zip_filename = result["filename"]

        # 先读入内存再删临时文件 —— Windows 下文件被占用时删不掉
        try:
            with open(zip_path, 'rb') as f:
                zip_bytes = f.read()
        finally:
            if os.path.exists(zip_path):
                os.remove(zip_path)

        return send_file(
            io.BytesIO(zip_bytes),
            mimetype='application/zip',
            as_attachment=True,
            download_name=zip_filename
        )
    except ValueError as e:
        return error_response("NOT_FOUND", str(e), 404)
    except Exception as e:
        logger.exception("导出项目失败")
        return error_response("EXPORT_FAILED", str(e), 500)

@api_bp.route('/projects/<project_id>/content', methods=['DELETE'])
def clear_all_content(project_id: str):
    """
    清空项目所有章节的正文内容（不清空大纲）
    DELETE /api/projects/:id/content
    """
    try:
        count = chapter_service.clear_all_content(project_id)
        return success_response({"cleared": count}, f"已清空 {count} 章的正文内容")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("清空内容失败")
        return error_response("INTERNAL_ERROR", str(e), 500)




@api_bp.route('/projects/import', methods=['POST'])
def import_project():
    """
    导入项目 —— 支持两种提交方式(同一个接口,不重复注册路由):
    1. multipart/form-data 上传 zip,字段名:file
    2. application/json 提交 { projectData: {...} }
    """
    import tempfile

    try:
        # ---- 方式1: 上传 zip 文件 ----
        if 'file' in request.files:
            file = request.files['file']
            if not file.filename:
                return error_response("VALIDATION_ERROR", "未选择文件", 400)

            # 保存上传文件到临时位置
            temp_fd, temp_path = tempfile.mkstemp(suffix='.zip')
            os.close(temp_fd)
            file.save(temp_path)

            try:
                result = novel_service.import_project(temp_path)
                return success_response(result, "项目导入成功", 201)
            finally:
                # 清理临时文件
                if os.path.exists(temp_path):
                    os.remove(temp_path)

        # ---- 方式2: JSON 提交项目数据 ----
        data = request.get_json(silent=True) or {}
        project_data = data.get('projectData')
        if not project_data:
            return error_response("VALIDATION_ERROR", "缺少文件字段: file 或项目数据: projectData", 400)

        migrated_data = chapter_service.import_project(project_data)
        result = novel_service.import_project_data(migrated_data)
        return success_response(result, "项目导入成功", 201)

    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e), 400)
    except Exception as e:
        logger.exception("导入项目失败")
        return error_response("IMPORT_FAILED", str(e), 500)


# ---------------------------------------------------------------------------
# 章节管理
# ---------------------------------------------------------------------------

@api_bp.route('/projects/<project_id>/chapters', methods=['GET'])
def list_chapters(project_id: str):
    """
    获取章节列表
    GET /api/projects/:id/chapters
    """
    try:
        chapters = chapter_service.list_chapters(project_id)
        return success_response(chapters)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("列出章节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>', methods=['GET'])
def get_chapter(project_id: str, chapter_id: str):
    """
    获取单章节详情
    GET /api/projects/:id/chapters/:cid
    """
    try:
        chapter = chapter_service.get_chapter(project_id, chapter_id)
        return success_response(chapter)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("获取章节详情失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>', methods=['PUT'])
def update_chapter(project_id: str, chapter_id: str):
    """
    更新章节(大纲/内容)
    PUT /api/projects/:id/chapters/:cid
    """
    data = request.get_json(silent=True) or {}
    try:
        chapter = chapter_service.update_chapter(project_id, chapter_id, data)
        return success_response(chapter, "章节更新成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("更新章节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>', methods=['DELETE'])
def delete_chapter(project_id: str, chapter_id: str):
    """
    删除章节
    DELETE /api/projects/:id/chapters/:cid
    """
    try:
        chapter_service.delete_chapter(project_id, chapter_id)
        return success_response(message="章节删除成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("删除章节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>/regenerate', methods=['POST'])
def regenerate_chapter(project_id: str, chapter_id: str):
    """
    重新生成(清空后续章节内容)
    POST /api/projects/:id/chapters/:cid/regenerate
    """
    try:
        project = chapter_service.regenerate_chapter(project_id, chapter_id)
        return success_response(project, "重新生成成功,后续章节内容已清空")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("重新生成章节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


# ============================================================================
# 节(Sections)管理 - v1.1 新增
# ============================================================================

@api_bp.route('/projects/<project_id>/chapters/<chapter_id>/sections', methods=['GET'])
def list_sections(project_id: str, chapter_id: str):
    """
    获取章节下的所有节
    GET /api/projects/:id/chapters/:cid/sections
    """
    try:
        sections = chapter_service.list_sections(project_id, chapter_id)
        return success_response(sections)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("列出节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>/sections', methods=['POST'])
def create_section(project_id: str, chapter_id: str):
    """
    新增一节
    POST /api/projects/:id/chapters/:cid/sections
    """
    data = request.get_json(silent=True) or {}
    try:
        section = chapter_service.create_section(project_id, chapter_id, data)
        return success_response(section, "节创建成功", 201)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("创建节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>/sections/<section_id>', methods=['GET'])
def get_section(project_id: str, chapter_id: str, section_id: str):
    """
    获取某一节详情
    GET /api/projects/:id/chapters/:cid/sections/:sid
    """
    try:
        section = chapter_service.get_section(project_id, chapter_id, section_id)
        if section is None:
            return error_response("NOT_FOUND", "节不存在", 404)
        return success_response(section)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("获取节详情失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>/sections/<section_id>', methods=['PUT'])
def update_section(project_id: str, chapter_id: str, section_id: str):
    """
    更新某一节
    PUT /api/projects/:id/chapters/:cid/sections/:sid
    """
    data = request.get_json(silent=True) or {}
    try:
        section = chapter_service.update_section(project_id, chapter_id, section_id, data)
        return success_response(section, "节更新成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("更新节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>/sections/<section_id>', methods=['DELETE'])
def delete_section(project_id: str, chapter_id: str, section_id: str):
    """
    删除某一节
    DELETE /api/projects/:id/chapters/:cid/sections/:sid
    """
    try:
        chapter_service.delete_section(project_id, chapter_id, section_id)
        return success_response(message="节删除成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("删除节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/projects/<project_id>/chapters/<chapter_id>/sections/split', methods=['POST'])
def split_sections(project_id: str, chapter_id: str):
    """
    自动拆分章节为多个节
    POST /api/projects/:id/chapters/:cid/sections/split
    Body: { "targetWordCount": 3000, "sectionWordCount": 1500 }
    """
    data = request.get_json(silent=True) or {}
    section_outlines = data.get('sectionOutlines', [])

    try:
        target_word_count = _int_param(data, 'targetWordCount', 3000, minimum=1, maximum=1000000)
        section_word_count = _int_param(data, 'sectionWordCount', 1500, minimum=1, maximum=1000000)
        result = chapter_service.split_chapter_into_sections(
            project_id, chapter_id, target_word_count, section_word_count,
            section_outlines=section_outlines
        )
        return success_response(result, "拆分成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("拆分节失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/generate/section-outlines', methods=['POST'])
def generate_section_outlines():
    """
    为章节生成节摘要
    POST /api/generate/section-outlines
    Body: { "projectId": "xxx", "chapterId": "xxx", "targetWordCount": 5000, "sectionWordCount": 1500 }
    """
    data = request.get_json(silent=True) or {}
    project_id = data.get('projectId')
    chapter_id = data.get('chapterId')

    if not project_id or not chapter_id:
        return error_response("VALIDATION_ERROR", "缺少必要参数")

    try:
        target_word_count = _int_param(data, 'targetWordCount', 3000, minimum=1, maximum=1000000)
        section_word_count = _int_param(data, 'sectionWordCount', 1500, minimum=1, maximum=1000000)
        result = chapter_service.generate_section_outlines(
            project_id, chapter_id,
            target_word_count, section_word_count,
            _current_model_service
        )

        # 保存节摘要到章节数据
        try:
            chapter_service.update_chapter_sections(
                project_id, chapter_id,
                result.get('sections', [])
            )
        except Exception as e:
            logger.warning(f"保存节摘要失败: {e}")

        return success_response(result, "节摘要生成成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("生成节摘要失败")
        return error_response("GENERATION_FAILED", str(e), 500)


@api_bp.route('/generate/section-content', methods=['POST'])
def generate_section_content():
    """
    生成某一节的正文
    POST /api/generate/section-content
    Body: { "projectId": "xxx", "chapterId": "1", "sectionId": "1" }
    """
    data = request.get_json(silent=True) or {}
    project_id = data.get('projectId')
    chapter_id = data.get('chapterId')
    section_id = data.get('sectionId')

    if not project_id or not chapter_id or not section_id:
        return error_response("VALIDATION_ERROR", "缺少必要参数: projectId, chapterId, sectionId")

    try:
        result = chapter_service.generate_section_content(
            project_id, chapter_id, section_id,
            _current_model_service
        )
        return success_response(result, "节正文生成成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("生成节正文失败")
        return error_response("GENERATION_FAILED", str(e), 500)


@api_bp.route('/generate/all-content', methods=['POST'])
def generate_all_content():
    """
    批量生成所有节正文
    POST /api/generate/all-content
    Body: { "projectId": "xxx" }
    """
    data = request.get_json(silent=True) or {}
    project_id = data.get('projectId')

    if not project_id:
        return error_response("VALIDATION_ERROR", "缺少 projectId")

    try:
        queue = chapter_service.get_batch_generate_queue(project_id)
        if not queue:
            return success_response({"queue": [], "total": 0}, "没有需要生成的节")
        return success_response({"queue": queue, "total": len(queue)}, f"待生成 {len(queue)} 个节")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("获取生成队列失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


# 全局停止标志
_batch_generate_stop_flag = False

# 全局生成进度状态
_batch_generate_status = {
    "active": False,
    "current_chapter": "",
    "current_step": "",  # outline, split, section_outline, content
    "current_section": "",
    "total_chapters": 0,
    "completed_chapters": 0,
    "progress_pct": 0,
    "total_words": 0,
    "message": ""
}

def set_batch_generate_status(**kwargs):
    """更新生成进度状态"""
    global _batch_generate_status
    for k, v in kwargs.items():
        if k in _batch_generate_status:
            _batch_generate_status[k] = v

def get_batch_generate_status():
    """获取生成进度状态"""
    return _batch_generate_status.copy()


@api_bp.route('/generate/batch-all/start', methods=['POST'])
def batch_generate_all_start():
    """
    一键生成所有内容(启动)
    POST /api/generate/batch-all/start
    Body: { "projectId": "xxx", "targetWordCount": 3000, "sectionWordCount": 1500, "force": true }
    """
    chapter_service.reset_batch_generate_stop()

    data = request.get_json(silent=True) or {}
    project_id = data.get('projectId')
    force = data.get('force', False)

    if not project_id:
        return error_response("VALIDATION_ERROR", "缺少 projectId")

    try:
        target_word_count = _int_param(data, 'targetWordCount', 3000, minimum=1, maximum=1000000)
        section_word_count = _int_param(data, 'sectionWordCount', 1500, minimum=1, maximum=1000000)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))

    try:
        # 如果是强制模式,重置所有章节状态
        if force:
            chapter_service.reset_all_chapters_status(project_id)

        # 启动后台生成
        import threading

        # 先获取总章节数
        all_chapters = chapter_service.list_chapters(project_id)
        total_ch = len(all_chapters)

        def run_batch_generate():
            set_batch_generate_status(
                active=True, current_chapter="", current_step="", current_section="",
                total_chapters=total_ch, completed_chapters=0, progress_pct=0,
                total_words=0, message="开始生成..."
            )

            def progress_callback(step, msg, progress):
                # 从 message 中解析章节进度,如 "处理第3章..." 或 "第3章已完成(跳过)"
                completed_ch = 0
                m = re.search(r'第(\d+)[章节]', msg)
                if m:
                    completed_ch = int(m.group(1))
                elif progress is not None:
                    # 章节内步骤完成,根据 progress 估算完成章节数
                    completed_ch = round(progress * total_ch / 100) if total_ch > 0 else 0
                pct = progress if progress is not None else 0
                set_batch_generate_status(
                    current_step=step, message=msg,
                    total_chapters=total_ch, completed_chapters=completed_ch,
                    progress_pct=pct
                )

            try:
                results = chapter_service.batch_generate_all_content(
                    project_id,
                    _current_model_service,
                    target_word_count=target_word_count,
                    section_word_count=section_word_count,
                    progress_callback=progress_callback,
                    force_rewrite=force
                )
                set_batch_generate_status(
                    active=False, current_step="",
                    message=f"生成完成!共{results.get('total_words', 0)}字",
                    total_chapters=total_ch,
                    completed_chapters=total_ch,
                    progress_pct=100
                )
                logger.info(f"批量生成完成: {results}")
            except chapter_service.BatchGenerateStoppedException as e:
                # 用户主动停止,不能当成失败
                set_batch_generate_status(active=False, current_step="", message=f"已停止: {str(e)}")
                logger.info(f"批量生成被停止: {e}")
            except Exception as e:
                set_batch_generate_status(active=False, message=f"生成失败: {str(e)}")
                logger.exception("批量生成失败")

        thread = threading.Thread(target=run_batch_generate, daemon=True)
        thread.start()

        return success_response({"status": "started"}, "批量生成已启动(请查看服务器控制台查看进度)")
    except Exception as e:
        logger.exception("启动批量生成失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/generate/batch-all/stop', methods=['POST'])
def batch_generate_all_stop():
    """
    停止批量生成
    POST /api/generate/batch-all/stop
    """
    chapter_service.set_batch_generate_stop()
    return success_response({"status": "stopped"}, "已请求停止")


@api_bp.route('/generate/batch-all/status', methods=['GET'])
def batch_generate_all_status():
    """
    查询批量生成状态
    GET /api/generate/batch-all/status
    """
    status = get_batch_generate_status()
    status["stopped"] = chapter_service.is_batch_generate_stopped()
    return success_response(status)




# ---------------------------------------------------------------------------
# 模型服务
# ---------------------------------------------------------------------------

# 存储当前连接的模型服务信息(内存中)
_current_model_service: dict = {}

# 尝试从文件加载模型配置(持久化)
_MODEL_CONFIG_FILE = os.path.join(os.path.dirname(__file__), '..', 'model_config.json')
try:
    if os.path.exists(_MODEL_CONFIG_FILE):
        with open(_MODEL_CONFIG_FILE, 'r', encoding='utf-8') as f:
            saved = json.load(f)
        # 配置文件里不该有 API Key —— 远端 key 一律从环境变量读
        saved.pop('apiKey', None)
        _current_model_service.update(saved)
        logger.info(f"已加载模型配置: {_current_model_service.get('type')} @ {_current_model_service.get('host')}:{_current_model_service.get('port')}")
except Exception as e:
    logger.warning(f"加载模型配置失败: {e}")


@api_bp.route('/connect', methods=['POST'])
def connect_model():
    """
    检测并连接模型服务
    POST /api/connect
    POST body: { host, port, model, serviceType?, apiKey?, endpoint? }
    """
    data = request.get_json(silent=True) or {}
    host = data.get("host") or "127.0.0.1"
    port = data.get("port")
    model = data.get("model")
    service_type = data.get("serviceType") or "ollama"
    api_key = data.get("apiKey")
    endpoint = data.get("endpoint")

    # 云端 API 不需要端口
    if service_type not in ["minimax", "openai"] and not port:
        return error_response("VALIDATION_ERROR", "缺少端口号")

    try:
        if port:
            port = int(port)

        # ---- 先验证连接,验证通过才落盘 ----
        # 之前是"先存后测",连接失败也会把错误配置写进去,并覆盖掉已有的 API Key
        if service_type == "ollama":
            result = model_service.detect_service(host, port)
            if not result:
                return error_response("CONNECTION_FAILED", f"无法连接到 {host}:{port},请确认服务已启动且端口正确")
            detected_type = result.get("type")
            # detect_service 会区分 llama.cpp / ollama,以实际探测结果为准
            if detected_type == "llama.cpp":
                service_type = "textgen-webui"
            else:
                service_type = detected_type or service_type
            result = {"type": service_type, "models": result.get("models") or [model or "default"]}

        elif service_type == "lmstudio":
            result = model_service.detect_openai_compatible(host, port)
            if not result:
                return error_response("CONNECTION_FAILED", f"无法连接到 LM Studio {host}:{port}")
            result = {"type": "lmstudio", "models": result.get("models") or [model or "default"]}

        elif service_type == "textgen-webui":
            result = model_service.detect_openai_compatible(host, port)
            if not result:
                return error_response("CONNECTION_FAILED", f"无法连接到 {host}:{port}")
            result = {"type": "textgen-webui", "models": result.get("models") or [model or "default"]}

        elif service_type in ["minimax", "openai"]:
            # 云端 API: 只校验 key 是否存在,不真的发请求(避免消耗额度)
            effective_key = api_key or _current_model_service.get("apiKey") or ""
            if not effective_key:
                return error_response("VALIDATION_ERROR", "API Key 不能为空")
            result = {"type": service_type, "models": [model or "default"]}

        else:
            # 未知类型:尝试自动检测
            detected = model_service.detect_service(host, port)
            if not detected:
                return error_response("CONNECTION_FAILED", f"无法连接到 {host}:{port}")
            service_type = "ollama" if detected.get("type") == "ollama" else "textgen-webui"
            result = {"type": service_type, "models": detected.get("models") or [model or "default"]}

        # ---- 验证通过,再保存配置 ----
        # 空字符串不覆盖已有值,否则前端"检测"一次就会把 API Key 清空
        _current_model_service["host"] = host
        if port is not None:
            _current_model_service["port"] = port
        if model:
            _current_model_service["model"] = model
        _current_model_service["type"] = service_type
        if api_key:
            _current_model_service["apiKey"] = api_key
        if endpoint:
            _current_model_service["endpoint"] = endpoint

        # 落盘时**不写 API Key** —— key 只放内存和进程环境变量里,
        # 明文存到配置文件会随备份/同步泄露
        try:
            persistable = {k: v for k, v in _current_model_service.items() if k != 'apiKey'}
            with open(_MODEL_CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(persistable, f, ensure_ascii=False, indent=2)
            logger.info(f"模型配置已保存: {service_type} @ {host}:{port}")
        except Exception as e:
            logger.warning(f"保存模型配置失败: {e}")

        return success_response(result, "连接成功")

    except ValueError as e:
        return error_response("CONNECTION_FAILED", str(e), 404)
    except Exception as e:
        logger.exception("连接模型服务失败")
        return error_response("INTERNAL_ERROR", str(e), 500)


@api_bp.route('/generate/outline', methods=['POST'])
def generate_outline():
    """
    生成大纲
    POST /api/generate/outline
    POST body: { novel_id, chapter_id, prompt, temperature?, top_p?, max_tokens? }
    """
    data = request.get_json(silent=True) or {}
    novel_id = data.get("novel_id")
    chapter_id = data.get("chapter_id")
    prompt = data.get("prompt")

    if not novel_id or not chapter_id or not prompt:
        return error_response("VALIDATION_ERROR", "缺少必要参数: novel_id, chapter_id, prompt")

    try:
        temperature = _float_param(data, "temperature", 0.7, minimum=0.0, maximum=2.0)
        top_p = _float_param(data, "top_p", 0.9, minimum=0.0, maximum=1.0)
        max_tokens = _int_param(data, "max_tokens", 8192, minimum=1, maximum=1000000)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))

    try:
        result = model_service.generate(
            prompt, _current_model_service,
            temperature=temperature, top_p=top_p, max_tokens=max_tokens,
            system=OUTLINE_SYSTEM_PROMPT
        )
        return success_response({"generated": result}, "大纲生成成功")
    except Exception as e:
        logger.exception("生成大纲失败")
        return error_response("GENERATION_FAILED", str(e), 500)


@api_bp.route('/generate/batch-outlines', methods=['POST'])
def generate_batch_outlines():
    """
    批量生成大纲(分批生成,每批10章,自动承接上下文)
    POST /api/generate/batch-outlines
    POST body: { novel_id }

    逻辑:
    1. 找到所有待生成大纲的章节
    2. 按每批10章分批生成
    3. 每批提示词包含:全局设定 + 已生成章节的大纲 + 本批章节要求
    4. 自动循环直到全部完成
    """
    data = request.get_json(silent=True) or {}
    novel_id = data.get("novel_id")

    if not novel_id:
        return error_response("VALIDATION_ERROR", "缺少 novel_id")

    try:
        # 获取小说信息
        novel = novel_service.get_project(novel_id)
        if not novel:
            return error_response("NOT_FOUND", "项目不存在", 404)

        chapters = chapter_service.list_chapters(novel_id)
        if not chapters:
            return error_response("VALIDATION_ERROR", "该项目没有章节", 400)

        # 进度收集
        progress_messages = []
        def progress_callback(step, msg, progress):
            progress_messages.append({"step": step, "message": msg, "progress": progress})
            logger.info(f"[批量大纲] {step}: {msg}")

        # 调用分批生成(自动承接上下文)
        results = chapter_service.batch_generate_chapter_outlines(
            novel_id,
            _current_model_service,
            progress_callback=progress_callback
        )

        return success_response({
            "batches": results.get("batches", 0),
            "chapters_generated": results.get("chapters_generated", 0),
            "errors": results.get("errors", []),
            "progress": progress_messages
        }, f"批量生成完成:共{results.get('chapters_generated', 0)}章")

    except Exception as e:
        logger.exception("批量生成大纲失败")
        return error_response("GENERATION_FAILED", str(e), 500)



# 章节标题行:行首(可带 markdown 粗体) + 第X章 + 半角/全角冒号
# 冒号必须同时支持 ':' 和 '：' —— 中文模型输出几乎都用全角冒号
_CHAPTER_HEADER_RE = re.compile(
    r'(?:^|\n)[ \t]*\*{0,2}第[ \t]*([一二三四五六七八九十百零两\d]+)[ \t]*章[ \t]*[：:]'
)
_CHAPTER_TITLE_RE = re.compile(
    r'^\*{0,2}第[ \t]*[一二三四五六七八九十百零两\d]+[ \t]*章[ \t]*[：:]?[ \t]*(.*)$'
)
_CN_NUM_MAP = {'零': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
               '六': 6, '七': 7, '八': 8, '九': 9, '两': 2}


def _parse_cn_number(text):
    """中文数字转整数,支持 一~九十九(如 十一 / 二十 / 二十一)"""
    text = (text or '').strip()
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    if '十' not in text:
        total = 0
        for ch in text:
            if ch not in _CN_NUM_MAP:
                return 0
            total = total * 10 + _CN_NUM_MAP[ch]
        return total
    head, _, tail = text.partition('十')
    tens = _CN_NUM_MAP.get(head, 1) if head else 1
    if not tail:
        return tens * 10
    if tail not in _CN_NUM_MAP:
        return 0
    return tens * 10 + _CN_NUM_MAP[tail]


def _clean_chapter_body(block):
    """
    从章节块中提取正文内容。
    去掉标题行和 markdown 装饰,保留全部正文段落 —— 不能只取最后一句。
    """
    lines = block.split('\n')
    body = lines[1:] if len(lines) > 1 else []

    # 去掉块尾部的空行和分隔线
    while body:
        tail = body[-1].strip()
        if not tail or tail.startswith('---') or tail.startswith('***') or tail.startswith('==='):
            body.pop()
        else:
            break

    text = '\n'.join(body)
    text = re.sub(r'\*+', '', text)          # 去掉粗体标记
    text = re.sub(r'^#{1,6}[ \t]*', '', text, flags=re.MULTILINE)  # 去掉 markdown 标题标记
    text = re.sub(r'[ \t]+$', '', text, flags=re.MULTILINE)
    return text.strip()


def _extract_chapter_title(header_line):
    """从章节标题行提取纯标题文本"""
    header_line = header_line.strip()
    match = _CHAPTER_TITLE_RE.match(header_line)
    if match:
        title = match.group(1).strip()
    else:
        title = header_line
    return title.strip('*').strip().strip('*').strip()


def _parse_batch_outlines(generated_text, pending_chapters):
    """解析批量生成的大纲 - 优先JSON格式,兼容文本格式"""
    valid_orders = set(ch.get('order', 0) for ch in pending_chapters)
    outlines = {}

    # ========== 策略0:优先尝试JSON解析 ==========
    try:
        json_text = generated_text.strip()
        json_text = re.sub(r'^```json\s*', '', json_text, flags=re.MULTILINE)
        json_text = re.sub(r'^```\s*$', '', json_text, flags=re.MULTILINE)
        json_text = json_text.strip()

        data = json.loads(json_text)
        chapters = None
        if isinstance(data, dict) and 'chapters' in data:
            chapters = data['chapters']
        elif isinstance(data, list):
            chapters = data

        if chapters:
            for ch in chapters:
                if not isinstance(ch, dict):
                    continue
                order = ch.get('order')
                if order is None:
                    continue
                try:
                    order = int(order)
                except (ValueError, TypeError):
                    continue
                if order not in valid_orders:
                    continue
                title = (ch.get('title') or '').strip()
                outline = (ch.get('outline') or '').strip()
                if outline:
                    full_text = f"{title}:{outline}" if title else outline
                    outlines[order] = full_text
                    logger.info(f"第{order}章(JSON){title}:{len(outline)}字")

            if outlines:
                logger.info(f"JSON解析成功:{len(outlines)}章节")
                return outlines
    except Exception as e:
        logger.info(f"JSON解析失败: {e}")

    # ========== 文本解析作为备选 ==========
    logger.info("使用文本解析...")

    text = generated_text
    text = re.sub(r'<\|channel\|>[^<]*<\|channel\]|<[^>]+>', '', text)
    text = re.sub(r'thought', '', text, flags=re.IGNORECASE)

    chapter_positions = []
    for m in _CHAPTER_HEADER_RE.finditer(text):
        order = _parse_cn_number(m.group(1))
        if order in valid_orders:
            chapter_positions.append((m.start(), order))

    logger.info(f"找到{len(chapter_positions)}个章节位置")

    for idx, (start_pos, order) in enumerate(chapter_positions):
        end_pos = chapter_positions[idx+1][0] if idx+1 < len(chapter_positions) else len(text)
        raw = text[start_pos:end_pos]

        header_line = raw.split('\n', 1)[0]
        chapter_title = _extract_chapter_title(header_line)

        content_text = _clean_chapter_body(raw)

        if content_text:
            full_text = f"{chapter_title}:{content_text}" if chapter_title else content_text
            outlines[order] = full_text
            logger.info(f"第{order}章{chapter_title}:{len(content_text)}字")
        else:
            # 只有标题没有正文,至少保留标题
            outlines[order] = chapter_title
            logger.info(f"第{order}章(仅标题){chapter_title}")

    logger.info(f"解析完成:{len(outlines)}/{len(valid_orders)}")

    if len(outlines) == 0:
        logger.error("未能解析出任何章节")
        return None

    return outlines


@api_bp.route('/generate/raw', methods=['POST'])
def generate_raw():
    """只生成文本,不解析"""
    data = request.get_json(silent=True) or {}
    prompt = data.get('prompt', '')

    if not prompt:
        return error_response("VALIDATION_ERROR", "缺少prompt参数", 400)

    try:
        generated = model_service.generate(
            prompt, _current_model_service,
            temperature=0.5, top_p=0.85, max_tokens=4000
        )
        return success_response({"content": generated}, "生成完成")
    except Exception as e:
        return error_response("GENERATION_FAILED", str(e), 500)


@api_bp.route('/parse/outlines', methods=['POST'])
def parse_outlines():
    """手动解析大纲文本"""
    data = request.get_json(silent=True) or {}
    raw_text = data.get('text', '')
    novel_id = data.get('novel_id', '')

    if not raw_text:
        return error_response("VALIDATION_ERROR", "缺少text参数", 400)

    if not novel_id:
        return error_response("VALIDATION_ERROR", "缺少novel_id参数", 400)

    # 获取章节信息
    chapters = chapter_service.list_chapters(novel_id)
    if not chapters:
        return error_response("VALIDATION_ERROR", "没有章节", 400)

    chapters_sorted = sorted(chapters, key=lambda c: c.get('order', 0))

    # 调用解析器
    outlines = _parse_batch_outlines(raw_text, chapters_sorted)

    if outlines is None or len(outlines) == 0:
        return error_response("PARSE_FAILED", "解析失败,无法提取章节大纲", 400)

    return success_response({
        "outlines": outlines,
        "count": len(outlines)
    }, f"解析成功: {len(outlines)} 章")


@api_bp.route('/generate/batch-outlines/preview', methods=['GET', 'POST'])
def preview_batch_outlines_prompt():
    """预览批量生成大纲的提示词(分批版)"""
    novel_id = request.args.get('novel_id')
    if not novel_id:
        return error_response("VALIDATION_ERROR", "缺少novel_id参数", 400)

    novel = novel_service.get_project(novel_id)
    if not novel:
        return error_response("NOT_FOUND", "项目不存在", 404)

    # 检查是否有表单覆盖值(前端传入当前表单的值)
    override_data = request.get_json(silent=True) or {}
    if override_data:
        # 使用前端传入的值覆盖小说数据
        for key in ['world', 'style', 'plot', 'chars', 'title']:
            if key in override_data and override_data[key]:
                novel[key] = override_data[key]

    chapters = chapter_service.list_chapters(novel_id)
    if not chapters:
        return error_response("VALIDATION_ERROR", "该项目没有章节", 400)

    chapters_sorted = sorted(chapters, key=lambda c: c.get('order', 0))

    # 找到所有待生成章节
    pending = [ch for ch in chapters_sorted if ch.get('outlineStatus') != 'confirmed']
    # 已确认章节
    confirmed = [ch for ch in chapters_sorted if ch.get('outlineStatus') == 'confirmed']

    if not pending:
        return jsonify({"prompt": None, "message": "所有章节大纲已确认"})

    BATCH_SIZE = 10
    total_batches = (len(pending) + BATCH_SIZE - 1) // BATCH_SIZE

    # 只预览第一批的提示词(展示分批逻辑)
    first_batch = pending[:BATCH_SIZE]
    start_ch = first_batch[0].get('order', 1)
    end_ch = first_batch[-1].get('order', start_ch)

    # 构建已有的章节大纲(用于上下文承接)
    previous_outlines = []
    for ch in confirmed:
        if ch.get('outline'):
            previous_outlines.append({
                'chapter': ch.get('order'),
                'title': ch.get('title', f"第{ch.get('order')}章"),
                'outline': ch.get('outline', '')
            })

    # 调用 chapter_service 的提示词构建(新的分批逻辑)
    system_prompt, user_prompt = chapter_service._build_batch_outline_prompt(
        novel, first_batch, start_ch, end_ch,
        len(chapters_sorted), previous_outlines
    )

    full_prompt = f"=== SYSTEM PROMPT ===\n{system_prompt}\n\n=== USER PROMPT ===\n{user_prompt}"

    return jsonify({
        "prompt": full_prompt,
        "pending_count": len(pending),
        "confirmed_count": len(confirmed),
        "total_batches": total_batches,
        "batch_size": BATCH_SIZE,
        "current_batch": 1,
        "batch_range": f"第{start_ch}-{end_ch}章",
        "message": f"共{len(pending)}章待生成,分{total_batches}批,每批{BATCH_SIZE}章"
    })


@api_bp.route('/generate/chapter-prompt/preview', methods=['POST'])
def preview_chapter_prompt():
    """预览单章生成的提示词"""
    data = request.get_json(silent=True) or {}
    novel_id = data.get("novel_id")
    chapter_id = data.get("chapter_id")
    outline = data.get("outline", "")
    requirement = data.get("requirement", "")
    prompt_type = data.get("type", "content")  # outline 或 content

    if not novel_id:
        return error_response("VALIDATION_ERROR", "缺少novel_id参数", 400)

    novel = novel_service.get_project(novel_id)
    if not novel:
        return error_response("NOT_FOUND", "项目不存在", 404)

    chapter = None
    if chapter_id:
        chapter = chapter_service.get_chapter(novel_id, chapter_id)

    lines = []

    if prompt_type == "outline":
        # 大纲生成提示词 - System Prompt + User Prompt 结构
        lines.append("=== SYSTEM PROMPT ===")
        world = novel.get('world', '')
        if world:
            # 用户填写了世界观(可能包含Role/Mission等),直接使用
            lines.append(world)
        else:
            # 使用默认的系统级设定
            lines.append("Role: 小说大纲设计师")
            lines.append(f"Writing Style: {novel.get('style') or '无特定风格'}")
        lines.append("Core Task: 根据提供的信息,为指定章节设计完整的大纲")
        lines.append("Constraints:")
        lines.append("- 大纲需要包含情节发展、人物转变、场景转换")
        lines.append("- 每章大纲150-300字")
        lines.append("- 输出JSON格式:{title, outline}")
        lines.append("")
        lines.append("=== USER PROMPT ===")
        lines.append("")
        lines.append("【小说基本信息】")
        lines.append(f"小说标题:{novel.get('title', '未命名')}")
        if novel.get('style'):
            lines.append(f"风格:{novel.get('style')}")
        if novel.get('plot'):
            lines.append(f"主线剧情:{novel.get('plot')}")
        if novel.get('chars'):
            lines.append(f"主要人物:{novel.get('chars')}")

        if chapter:
            lines.append("")
            lines.append("【章节信息】")
            lines.append(f"当前章节:第{chapter.get('order', '?')}章")
            if chapter.get('title'):
                lines.append(f"已有标题:{chapter.get('title')}")
            ch_outline = chapter.get('outline') or chapter.get('synopsis') or ''
            if ch_outline:
                lines.append(f"已有大纲:{ch_outline[:300]}")

        if outline:
            lines.append("")
            lines.append("【用户修改】")
            lines.append(f"编辑后大纲:{outline[:300]}")

        if requirement:
            lines.append("")
            lines.append(f"【特殊要求】{requirement}")

        lines.append("")
        lines.append("【任务】")
        lines.append("请输出JSON格式的大纲,包含title(章节标题)和outline(章节大纲)两个字段。")
    else:
        # 内容生成提示词 - 直接调用实际的 prompt 构建函数，保证预览和实际完全一致
        # 构造虚拟 section 对象（包含用户覆盖的 outline）
        ch_outline = outline or (chapter.get('outline') or chapter.get('synopsis') or '') if chapter else (outline or '')
        dummy_section = {
            'id': 'preview',
            'order': 1,
            'title': chapter.get('title', '第1节') if chapter else '第1节',
            'outline': ch_outline,
            'wordCount': chapter.get('wordCount', 3000) if chapter else 3000,
            'content': '',
        }
        # 使用实际的构建函数，确保预览和实际生成一致
        full_prompt = chapter_service._build_section_content_prompt(
            novel_id, novel, chapter or {}, dummy_section
        )
        # 如果用户有额外要求，追加到末尾
        if requirement:
            full_prompt += f"\n\n【额外写作要求】{requirement}"
        lines.append(full_prompt)

    prompt = "\n".join(lines)

    return jsonify({
        "prompt": prompt,
        "message": "预览成功"
    })


@api_bp.route('/generate/content', methods=['POST'])
def generate_content():
    """
    生成正文(按节生成,如果有节摘要的话)
    POST /api/generate/content
    POST body: { novel_id, chapter_id, prompt, temperature?, top_p?, max_tokens? }
    """
    data = request.get_json(silent=True) or {}
    novel_id = data.get("novel_id")
    chapter_id = data.get("chapter_id")
    prompt = data.get("prompt")

    if not novel_id or not chapter_id:
        return error_response("VALIDATION_ERROR", "缺少必要参数: novel_id, chapter_id")

    try:
        temperature = _float_param(data, "temperature", 0.7, minimum=0.0, maximum=2.0)
        top_p = _float_param(data, "top_p", 0.9, minimum=0.0, maximum=1.0)
        max_tokens = _int_param(data, "max_tokens", 10000, minimum=1, maximum=1000000)
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))

    try:
        # 检查章节是否有节摘要
        chapter = chapter_service.get_chapter(novel_id, chapter_id)
        sections = chapter.get("sections", {})

        if sections and len(sections) > 0:
            # 有节摘要,按节生成
            logger.info(f"按节生成正文:{novel_id}/{chapter_id},共{len(sections)}节")

            # 按顺序生成每节正文
            section_contents = []
            sorted_sections = sorted(sections.values(), key=lambda x: x.get("order", 0))

            for sec in sorted_sections:
                if not sec.get("outline"):
                    logger.warning(f"节 {sec.get('order')} 没有摘要,跳过")
                    continue

                logger.info(f"生成第{len(section_contents)+1}节:{sec.get('title')}")

                # 生成单节正文
                try:
                    sec_result = chapter_service.generate_section_content(
                        novel_id, chapter_id, str(sec["id"]),
                        _current_model_service
                    )
                    sec_content = sec_result.get("content", "")
                    if sec_content:
                        section_contents.append(sec_content)
                        logger.info(f"第{len(section_contents)}节生成完成:{len(sec_content)}字")
                except Exception as e:
                    logger.error(f"生成节 {sec.get('order')} 失败:{e}")
                    # 继续生成下一节

            # 拼接所有节内容,用分隔符隔开
            if section_contents:
                full_content = ("\n\n" + "="*30 + "\n\n").join(section_contents)
            else:
                full_content = ""

            # 保存到章节
            if full_content:
                chapter_service.update_chapter(novel_id, chapter_id, {
                    "content": full_content,
                    "contentStatus": "done"
                })

            return success_response({
                "generated": full_content,
                "sections_generated": len(section_contents),
                "total_words": len(full_content)
            }, f"生成成功:{len(section_contents)}节,共{len(full_content)}字")
        else:
            # 没有节摘要,按传统方式生成整章
            if not prompt:
                return error_response("VALIDATION_ERROR", "缺少必要参数: prompt")

            logger.info(f"整章生成:{novel_id}/{chapter_id}")

            # 按 service_type 路由
            result = model_service.generate(
                prompt, _current_model_service,
                temperature=temperature, top_p=top_p, max_tokens=max_tokens,
                system=CONTENT_SYSTEM_PROMPT
            )

            # 保存整章内容
            chapter_service.update_chapter(novel_id, chapter_id, {
                "content": result,
                "contentStatus": "done"
            })

            return success_response({"generated": result}, "正文生成成功")
    except Exception as e:
        logger.exception("生成正文失败")
        return error_response("GENERATION_FAILED", str(e), 500)


# ============================================================
# 世界状态 API
# ============================================================

@api_bp.route('/projects/<project_id>/world-state', methods=['GET'])
def get_world_state(project_id):
    """获取世界状态"""
    try:
        from services.world_state_service import get_world_state
        state = get_world_state(project_id)
        if state is None:
            return error_response("NOT_FOUND", "世界状态不存在", 404)
        return success_response(state, "世界状态获取成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("获取世界状态失败")
        return error_response("GET_FAILED", str(e), 500)


@api_bp.route('/projects/<project_id>/world-state', methods=['PUT'])
def update_world_state(project_id):
    """更新世界状态(手动编辑)"""
    try:
        if not novel_service.get_project(project_id):
            return error_response("NOT_FOUND", "项目不存在", 404)
        data = request.get_json(silent=True) or {}
        from services.world_state_service import save_world_state
        save_world_state(project_id, data)
        return success_response(data, "世界状态更新成功")
    except ValueError as e:
        return error_response("VALIDATION_ERROR", str(e))
    except Exception as e:
        logger.exception("更新世界状态失败")
        return error_response("UPDATE_FAILED", str(e), 500)


@api_bp.route('/projects/<project_id>/world-state/generate', methods=['POST'])
def generate_world_state(project_id):
    """生成初始世界状态(模型自动生成)"""
    try:
        novel = novel_service.get_project(project_id)
        if not novel:
            return error_response("NOT_FOUND", "项目不存在", 404)

        from services.world_state_service import generate_initial_world_state, save_world_state, get_world_state

        # 前端传入的道具输入优先使用(不需要先保存项目)
        req_data = request.get_json(silent=True) or {}
        if req_data.get('items'):
            novel['items'] = req_data['items']
        if req_data.get('ordinary_items'):
            novel['ordinary_items'] = req_data['ordinary_items']

        # 强制重新生成(覆盖已有)
        state = generate_initial_world_state(novel, _current_model_service)
        save_world_state(project_id, state)
        return success_response(state, "世界状态已重新生成", 201)
    except Exception as e:
        logger.exception("生成世界状态失败")
        return error_response("GENERATION_FAILED", str(e), 500)


@api_bp.route('/projects/<project_id>/world-state/supplement', methods=['POST'])
def supplement_world_state(project_id):
    """智能补充:在现有世界状态基础上,追加模型分析出的补充内容"""
    try:
        novel = novel_service.get_project(project_id)
        if not novel:
            return error_response("NOT_FOUND", "项目不存在", 404)

        from services.world_state_service import get_world_state, save_world_state, _get_empty_world_state

        req_data = request.get_json(silent=True) or {}
        user_items = req_data.get('items', '')
        user_ordinary_items = req_data.get('ordinary_items', '')

        # 获取现有世界状态(没有则用空状态)
        existing_state = get_world_state(project_id)
        if not existing_state:
            existing_state = _get_empty_world_state()

        # 用用户的原始输入覆盖/初始化 items 和 ordinary_items
        if user_items:
            existing_state['items'] = { '_用户输入': { 'holder': '', 'location': '', 'status': user_items, 'note': '' } }
        if user_ordinary_items:
            existing_state['ordinary_items'] = user_ordinary_items

        # 调用模型生成补充内容
        from services.world_state_service import generate_world_state_supplement
        updated_state = generate_world_state_supplement(
            project_id, novel, existing_state, user_items, user_ordinary_items, _current_model_service
        )

        save_world_state(project_id, updated_state)
        return success_response(updated_state, "智能补充完成", 201)
    except Exception as e:
        logger.exception("智能补充失败")
        return error_response("SUPPLEMENT_FAILED", str(e), 500)
