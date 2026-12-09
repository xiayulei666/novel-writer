"""
Flask 应用入口 - 写小说项目
AI 辅助小说创作工具
"""
import logging
import os
from flask import Flask, jsonify, send_from_directory
from api.routes import api_bp

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False

# 注册 API 蓝图
app.register_blueprint(api_bp, url_prefix='/api')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 确保数据目录存在
os.makedirs(os.path.join(BASE_DIR, 'data', 'projects'), exist_ok=True)


@app.route('/')
def index():
    """返回主页面"""
    return send_from_directory(os.path.join(BASE_DIR, 'templates'), 'index.html')


@app.route('/health')
def health():
    """健康检查"""
    return jsonify({'status': 'ok'})


@app.errorhandler(404)
def handle_not_found(e):
    """未匹配路由也返回 JSON —— 前端 api() 直接 resp.json(),HTML 会解析失败"""
    return jsonify({"error": "NOT_FOUND", "message": "接口不存在"}), 404


@app.errorhandler(405)
def handle_method_not_allowed(e):
    """方法不允许"""
    return jsonify({"error": "METHOD_NOT_ALLOWED", "message": "请求方法不被允许"}), 405


@app.errorhandler(500)
def handle_internal_error(e):
    """服务器内部错误"""
    logger.exception("未捕获的服务器错误")
    return jsonify({"error": "INTERNAL_ERROR", "message": "服务器内部错误"}), 500


@app.errorhandler(Exception)
def handle_unexpected_error(e):
    """兜底:任何未处理的异常都返回 JSON,不能吐 HTML 错误页"""
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        code = e.code or 500
        return jsonify({"error": e.name.upper().replace(' ', '_'), "message": e.description}), code
    logger.exception("未捕获的异常")
    return jsonify({"error": "INTERNAL_ERROR", "message": str(e)}), 500


if __name__ == '__main__':
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5320
    logger.info(f"启动写小说服务 http://0.0.0.0:{port}")
    app.run(host='0.0.0.0', port=port, debug=os.environ.get('FLASK_DEBUG', 'false').lower() == 'true')
