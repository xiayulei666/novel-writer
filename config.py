"""
配置模块
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 数据目录:可用环境变量 NOVEL_DATA_DIR 覆盖
DATA_DIR = os.environ.get('NOVEL_DATA_DIR') or os.path.join(BASE_DIR, 'data', 'projects')

LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')
