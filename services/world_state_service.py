"""
world_state_service.py — 世界状态管理

管理小说世界的全局状态：人物、剧情、物品、环境
每章生成后自动更新状态，下一章生成时注入当前状态
"""
import json
import os
import re
import logging
from typing import Optional

logger = logging.getLogger(__name__)

def _get_world_state_path(project_id: str) -> str:
    """获取世界状态文件路径"""
    from services.novel_service import _get_project_dir
    return os.path.join(_get_project_dir(project_id), 'world_state.json')


def get_world_state(project_id: str) -> Optional[dict]:
    """读取世界状态"""
    path = _get_world_state_path(project_id)
    if not os.path.exists(path):
        return None
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def save_world_state(project_id: str, state: dict) -> None:
    """保存世界状态"""
    path = _get_world_state_path(project_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ============================================================
# 初始世界状态生成
# ============================================================

INITIAL_WORLD_STATE_TEMPLATE = """【小说基本信息】
标题：{title}
主线剧情：{plot}
人物设定：{chars}
风格：{style}

请根据以上信息，生成初始世界状态。"""

INITIAL_WORLD_STATE_SCHEMA = """
【任务】
请为这部小说生成初始世界状态，包含以下四个部分：

1. 人物状态（主要人物3-5人的初始状态）
2. 剧情状态（当前剧情阶段、已发生事件、悬念伏笔）
3. 重要物品/道具状态（需要追踪状态变化的道具，如会影响剧情的关键物品）
4. 环境状态（当前场景、时间、政治环境、世界观变量）

请用以下JSON格式输出（不要前缀后缀，纯JSON）：
{
  "characters": {
    "人物名": {
      "appearance": {"outfit": "初始着装", "pose": "初始姿势", "expression": "初始表情"},
      "psychology": {"emotion": "初始情绪", "desire": "内心欲望", "thought": "当前想法"},
      "location": "当前位置",
      "relations": {}
    }
  },
  "plot": {
    "current_timeline": "当前时间线",
    "current_phase": "当前剧情阶段",
    "major_events": ["已发生事件1", "已发生事件2"],
    "suspense_queue": ["悬念1", "悬念2"],
    "unresolved_mysteries": []
  },
  "items": {
    "物品名": {
      "holder": "当前持有者",
      "location": "所处位置",
      "status": "状态",
      "note": "备注"
    }
  },
  "ordinary_items": {
    "普通道具描述（如红酒杯、床单等，仅用于场景描写，不追踪状态变化）": ""
  },
  "environment": {
    "current_scene": "当前场景",
    "time": "时间",
    "atmosphere": "氛围",
    "location": {"place": "具体地点", "faction": "所属势力"},
    "politics": {"regime_pressure": "制度压力", "social_mood": "社会风气", "key_policy": "关键政策"},
    "world_vars": {
      "male_female_ratio": "男女比例失衡程度",
      "gene_supremacy": "基因至上主义程度",
      "tech_level": "科技水平",
      "ethical_baseline": "伦理底线"
    }
  }
}
"""


def generate_initial_world_state(project: dict, model_service_info: dict) -> dict:
    """创建项目时，自动生成初始世界状态"""
    from services import model_service

    title = project.get('title') or '未命名'
    plot = project.get('plot') or '未设定'
    chars = project.get('chars') or '未设定'
    style = project.get('style') or '未设定'
    user_items = project.get('items', '')
    if isinstance(user_items, str):
        user_items = user_items.strip()
    else:
        user_items = ''

    user_items_hint = f"\n\n【用户提供的道具（重要）】\n{user_items}" if user_items else ""
    user_ord_items = project.get('ordinary_items', '')
    if isinstance(user_ord_items, str):
        user_ord_items = user_ord_items.strip()
    else:
        user_ord_items = ''
    user_ord_hint = f"\n\n【用户提供的普通道具】\n{user_ord_items}" if user_ord_items else ""

    prompt = f"""【小说基本信息】
标题：{title}
主线剧情：{plot}
人物设定：{chars}
风格：{style}{user_items_hint}{user_ord_hint}

【任务说明】
- items（重要物品）：需要追踪状态变化的道具，影响剧情的关键物品
- ordinary_items（普通道具）：仅用于场景/氛围描写的道具，如红酒杯、医院床单等，不需要追踪状态变化

{INITIAL_WORLD_STATE_SCHEMA}"""

    system_prompt = "你是一个专业的网络小说世界观设计师。"

    try:
        result = model_service.generate(
            prompt, model_service_info,
            temperature=0.3, top_p=0.85, max_tokens=4000,
            system=system_prompt
        )
    except Exception as e:
        logger.error(f"生成初始世界状态失败: {e}")
        return _get_empty_world_state()

    # 解析JSON
    state = _parse_world_state_json(result)

    # 普通道具：模型补充在前，用户输入在后
    if user_ord_items:
        model_ord = state.get('ordinary_items', '')
        if model_ord and model_ord.strip() and model_ord.strip() != user_ord_items.strip():
            state['ordinary_items'] = f"{model_ord}\n\n{user_ord_items}"
        else:
            state['ordinary_items'] = user_ord_items

    return state


def generate_world_state_supplement(project_id: str, project: dict, existing_state: dict,
                                    user_items: str, user_ordinary_items: str,
                                    model_service_info: dict) -> dict:
    """
    智能补充：基于小说设定，在用户输入的基础上追加补充内容。
    用户输入保持不变，模型补充的内容放在前面。
    """
    from services import model_service
    import re

    title = project.get('title', '未命名')
    plot = project.get('plot') or '未设定'
    chars = project.get('chars') or '未设定'
    style = project.get('style') or '未设定'

    # 已有角色列表
    existing_chars = existing_state.get('characters', {})
    existing_chars_text = ""
    if existing_chars:
        for name, data in existing_chars.items():
            rels = data.get('relations', {})
            rel_str = ', '.join([f"{k}: {v}" for k, v in rels.items()]) if isinstance(rels, dict) else str(rels)
            existing_chars_text += f"- {name}：{rel_str}\n"

    prompt = f"""【小说设定】
标题：{title}
主线：{plot[:600]}
人物：{chars[:600]}
风格：{style}

【用户已输入的重要道具】
{user_items if user_items else '（无）'}

【用户已输入的普通道具】
{user_ordinary_items if user_ordinary_items else '（无）'}

【已有角色】
{existing_chars_text if existing_chars_text else '（暂无）'}

【任务】
根据小说设定，推荐3-8个适合场景描写的普通道具（仅道具名，用逗号分隔）。
要求：符合小说的世界观、时代背景、剧情氛围。
只输出道具名，不要解释，不要其他内容。"""

    try:
        result = model_service.generate(
            prompt, model_service_info,
            temperature=0.3, top_p=0.85, max_tokens=500
        )
    except Exception as e:
        logger.warning(f"智能补充模型调用失败: {e}")
        return existing_state

    # 清理结果
    model_output = result.strip()
    logger.info(f"智能补充原始输出: {model_output[:200]}")

    # 追加到现有状态
    state = existing_state
    if model_output:
        current_ord = state.get('ordinary_items', '')
        if current_ord:
            state['ordinary_items'] = f"{model_output}\n\n{current_ord}"
        else:
            state['ordinary_items'] = model_output

    return state


def _get_empty_world_state() -> dict:
    """返回空的世界状态"""
    return {
        "characters": {},
        "plot": {
            "current_timeline": "",
            "current_phase": "",
            "major_events": [],
            "suspense_queue": [],
            "unresolved_mysteries": []
        },
        "items": {},
        "ordinary_items": {},
        "environment": {
            "current_scene": "",
            "time": "",
            "atmosphere": "",
            "location": {"place": "", "faction": ""},
            "politics": {"regime_pressure": "", "social_mood": "", "key_policy": ""},
            "world_vars": {
                "male_female_ratio": "",
                "gene_supremacy": "",
                "tech_level": "",
                "ethical_baseline": ""
            }
        }
    }


def _parse_world_state_json(text: str) -> dict:
    """从模型输出中解析JSON"""
    text = text.strip()
    # 去掉 markdown 代码块
    text = re.sub(r'^```json\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'^```\s*$', '', text, flags=re.MULTILINE)
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # 尝试提取 JSON 部分
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            try:
                return json.loads(match.group())
            except:
                pass
        logger.warning(f"无法解析世界状态JSON，使用空状态: {text[:200]}")
        return _get_empty_world_state()


# ============================================================
# 状态变化解析（从正文末尾提取）
# ============================================================

def parse_chapter_state_changes(text: str) -> dict:
    """
    从章节正文末尾提取【本章状态变化】段落
    返回结构化dict
    """
    # 找【本章状态变化】标记
    match = re.search(r'【本章状态变化】([\s\S]*)', text)
    if not match:
        return {}

    block = match.group(1).strip()
    changes = {
        "characters": {},
        "plot": {},
        "items": {},
        "environment": {}
    }

    current_section = None
    for line in block.split('\n'):
        line = line.strip()
        if not line or line.startswith('-') or line.startswith('*'):
            continue

        # 检测section header
        if line.startswith('人物状态：') or line.startswith('人物：'):
            current_section = 'characters'
            line = line.split('：', 1)[-1].strip() if '：' in line else line.replace('人物：', '')
        elif line.startswith('剧情状态：') or line.startswith('剧情：'):
            current_section = 'plot'
            line = line.split('：', 1)[-1].strip() if '：' in line else line.replace('剧情：', '')
        elif line.startswith('物品状态：') or line.startswith('物品：'):
            current_section = 'items'
            line = line.split('：', 1)[-1].strip() if '：' in line else line.replace('物品：', '')
        elif line.startswith('环境状态：') or line.startswith('环境：'):
            current_section = 'environment'
            line = line.split('：', 1)[-1].strip() if '：' in line else line.replace('环境：', '')
        elif line.startswith('【') or line.startswith('请') or line.startswith('以上'):
            current_section = None
            continue
        else:
            if not current_section:
                continue

        if not line:
            continue

        # 解析该行
        if current_section == 'characters':
            _parse_character_change(line, changes['characters'])
        elif current_section == 'plot':
            _parse_plot_change(line, changes['plot'])
        elif current_section == 'items':
            _parse_item_change(line, changes['items'])
        elif current_section == 'environment':
            _parse_env_change(line, changes['environment'])

    return changes


def _parse_character_change(line: str, target: dict):
    """解析人物状态变化行"""
    # 格式：人物名：属性[旧→新]；属性2[旧→新]
    # 或：人物名：属性=新值
    # 冒号要同时认全角和半角 —— 模型两种都出现过
    sep = '：' if '：' in line else (':' if ':' in line else None)
    if sep is None:
        return

    parts = line.split(sep, 1)
    name = parts[0].strip()
    content = parts[1].strip() if len(parts) > 1 else ''

    if not name:
        return

    if name not in target:
        target[name] = {}

    # 解析变化
    # 格式: 属性[旧→新]
    for change_match in re.finditer(r'([^\[\]＝=]+)\[([^\]→]+)→([^\]]+)\]', content):
        attr = change_match.group(1).strip()
        old_val = change_match.group(2).strip()
        new_val = change_match.group(3).strip()
        if attr:
            target[name][attr] = {"from": old_val, "to": new_val}

    # 格式: 属性=新值
    for simple_match in re.finditer(r'([^\[\]＝=；;]+)[＝=]([^；;]+)', content):
        attr = simple_match.group(1).strip()
        new_val = simple_match.group(2).strip()
        if attr and new_val:
            target[name][attr] = new_val


def _parse_plot_change(line: str, target: dict):
    """解析剧情状态变化"""
    # 格式1: 键：值        例: 当前阶段：冲突升级
    # 格式2: 键[旧→新]     例: 当前阶段[平静→冲突]
    # 格式3: 键[新值]       例: 当前阶段[冲突升级]
    if '：' in line:
        key, val = line.split('：', 1)
        target[key.strip()] = val.strip()
        return

    bracket = re.match(r'^\s*([^：:\[\]；;]+)\s*\[([^\]]*)\]', line)
    if bracket:
        key = bracket.group(1).strip()
        value = bracket.group(2).strip()
        if '→' in value:
            old, _, new = value.partition('→')
            target[key] = {"from": old.strip(), "to": new.strip()}
        elif key:
            target[key] = value
        return

    if '+' in line or '-' in line:
        # 新增事件等
        target['events'] = target.get('events', [])
        target['events'].append(line.strip())


def _parse_item_change(line: str, target: dict):
    """解析物品状态变化"""
    sep = '：' if '：' in line else (':' if ':' in line else None)
    if sep is None:
        return
    name, content = line.split(sep, 1)
    name = name.strip()
    if not name:
        return
    target[name] = {"change": content.strip()}


def _parse_env_change(line: str, target: dict):
    """解析环境状态变化"""
    sep = '：' if '：' in line else (':' if ':' in line else None)
    if sep is None:
        return
    key, val = line.split(sep, 1)
    target[key.strip()] = val.strip()


def apply_state_changes(project_id: str, changes: dict) -> None:
    """
    将解析出的状态变化应用到世界状态
    """
    state = get_world_state(project_id)
    if not state:
        logger.warning(f"项目 {project_id} 世界状态不存在，无法应用变化")
        return

    # 世界状态可能被手工编辑过,先补齐缺失的顶层结构,避免 KeyError
    state.setdefault('characters', {})
    state.setdefault('items', {})
    state.setdefault('plot', {})
    state.setdefault('environment', {})
    state['plot'].setdefault('major_events', [])
    state['environment'].setdefault('location', {})

    # 应用人物变化
    for char_name, char_changes in changes.get('characters', {}).items():
        if char_name not in state['characters']:
            state['characters'][char_name] = {
                "appearance": {"outfit": "", "pose": "", "expression": ""},
                "psychology": {"emotion": "", "desire": "", "thought": ""},
                "location": "",
                "relations": {}
            }
        # 已有的人物条目可能缺字段,补齐
        char = state['characters'][char_name]
        char.setdefault('appearance', {"outfit": "", "pose": "", "expression": ""})
        char.setdefault('psychology', {"emotion": "", "desire": "", "thought": ""})
        char.setdefault('relations', {})
        char.setdefault('location', "")

        for attr, change in char_changes.items():
            if isinstance(change, dict) and 'from' in change and 'to' in change:
                # 有from→to的变化
                if 'appearance' not in state['characters'][char_name]:
                    state['characters'][char_name]['appearance'] = {"outfit": "", "pose": "", "expression": ""}
                if 'psychology' not in state['characters'][char_name]:
                    state['characters'][char_name]['psychology'] = {"emotion": "", "desire": "", "thought": ""}
                # 推断新值为正向（假设状态变为新值）
                if attr in ['outfit', 'pose', 'expression']:
                    state['characters'][char_name]['appearance'][attr] = change['to']
                elif attr in ['emotion', 'desire', 'thought', 'location']:
                    state['characters'][char_name]['psychology'][attr] = change['to']
                elif attr == '情绪':
                    state['characters'][char_name]['psychology']['emotion'] = change['to']
                elif attr == '衣着':
                    state['characters'][char_name]['appearance']['outfit'] = change['to']
                elif attr == '姿势':
                    state['characters'][char_name]['appearance']['pose'] = change['to']
            elif isinstance(change, str):
                # 直接赋值
                if attr in ['emotion', '情绪']:
                    state['characters'][char_name]['psychology']['emotion'] = change
                elif attr in ['outfit', '衣着']:
                    state['characters'][char_name]['appearance']['outfit'] = change
                elif attr == 'location' or attr == '位置':
                    state['characters'][char_name]['location'] = change

    # 应用剧情变化
    for key, val in changes.get('plot', {}).items():
        if key == 'events':
            if 'major_events' not in state['plot']:
                state['plot']['major_events'] = []
            if isinstance(val, list):
                state['plot']['major_events'].extend(val)
            else:
                state['plot']['major_events'].append(str(val))
        elif key in state['plot']:
            if isinstance(val, str):
                state['plot'][key] = val

    # 应用物品变化
    for item_name, item_change in changes.get('items', {}).items():
        if item_name not in state['items']:
            state['items'][item_name] = {"holder": "", "location": "", "status": "", "note": ""}
        change_str = item_change.get('change', '') if isinstance(item_change, dict) else str(item_change)
        # 简单解析: holder[从A→B], location[从A→B]
        holder_match = re.search(r'持有者?\[([^\]→]+)→([^\]]+)\]', change_str)
        if holder_match:
            state['items'][item_name]['holder'] = holder_match.group(2).strip()
        loc_match = re.search(r'位置\[([^\]→]+)→([^\]]+)\]', change_str)
        if loc_match:
            state['items'][item_name]['location'] = loc_match.group(2).strip()
        status_match = re.search(r'状态\[([^\]→]+)→([^\]]+)\]', change_str)
        if status_match:
            state['items'][item_name]['status'] = status_match.group(2).strip()

    # 应用环境变化
    for key, val in changes.get('environment', {}).items():
        if key in ['time', '时间']:
            state['environment']['time'] = val
        elif key in ['atmosphere', '氛围']:
            state['environment']['atmosphere'] = val
        elif key in ['current_scene', '场景']:
            state['environment']['current_scene'] = val
        elif key == 'location' and isinstance(val, dict):
            if 'place' in val:
                state['environment']['location']['place'] = val['place']
            if 'faction' in val:
                state['environment']['location']['faction'] = val['faction']

    save_world_state(project_id, state)
    logger.info(f"世界状态已更新 (项目 {project_id})")


# ============================================================
# 提示词构建：将世界状态注入
# ============================================================

def build_world_state_prompt_block(state: dict, current_chapter_order: int = 0) -> str:
    """将世界状态构建为提示词文本块"""
    lines = []
    lines.append("")
    lines.append("=== 当前世界状态 ===")

    # 人物状态
    if state.get('characters'):
        lines.append("")
        lines.append("【人物状态】")
        for name, char in state['characters'].items():
            appearance = char.get('appearance', {})
            psychology = char.get('psychology', {})
            location = char.get('location', '')
            relations = char.get('relations', {})
            lines.append(f"◆ {name}")
            if appearance:
                outfit = appearance.get('outfit', '')
                pose = appearance.get('pose', '')
                expr = appearance.get('expression', '')
                if outfit: lines.append(f"  着装：{outfit}")
                if pose: lines.append(f"  姿势：{pose}")
                if expr: lines.append(f"  表情：{expr}")
            if psychology:
                emotion = psychology.get('emotion', '')
                desire = psychology.get('desire', '')
                thought = psychology.get('thought', '')
                if emotion: lines.append(f"  情绪：{emotion}")
                if desire: lines.append(f"  欲望：{desire}")
                if thought: lines.append(f"  想法：{thought}")
            if location: lines.append(f"  位置：{location}")
            if relations:
                for other, rel in relations.items():
                    # 兼容：关系可能是字符串（旧格式）或字典（新格式）
                    if isinstance(rel, dict):
                        attitude = rel.get('attitude', '')
                        intimacy = rel.get('intimacy', '')
                        status = rel.get('status', '')
                    else:
                        attitude = str(rel)
                        intimacy = ''
                        status = ''
                    rel_str = f"  对{other}：态度[{attitude}] 亲密度[{intimacy}] 状态[{status}]"
                    lines.append(rel_str)

    # 剧情状态
    if state.get('plot'):
        plot = state['plot']
        lines.append("")
        lines.append("【剧情状态】")
        if plot.get('current_timeline'): lines.append(f"  时间线：{plot['current_timeline']}")
        if plot.get('current_phase'): lines.append(f"  剧情阶段：{plot['current_phase']}")
        if plot.get('major_events'):
            lines.append(f"  已发生事件：{'；'.join(plot['major_events'][-5:])}")
        if plot.get('suspense_queue'):
            lines.append(f"  当前悬念：{'；'.join(plot['suspense_queue'])}")

    # 物品状态
    if state.get('items'):
        lines.append("")
        lines.append("【关键物品/道具】")
        for name, item in state['items'].items():
            holder = item.get('holder', '')
            location = item.get('location', '')
            status = item.get('status', '')
            lines.append(f"◆ {name}：持有者[{holder}] 位置[{location}] 状态[{status}]")

    # 普通道具（仅用于场景描写，不追踪状态）
    # 普通道具（仅用于场景描写，不追踪状态变化）
    if state.get('ordinary_items'):
        lines.append("")
        lines.append("【普通道具】（仅用于场景描写）")
        ord_items = state['ordinary_items']
        if isinstance(ord_items, str):
            # 字符串格式：直接作为描述性文本展示
            if ord_items.strip():
                lines.append(ord_items.strip())
        elif isinstance(ord_items, dict):
            for name, desc in ord_items.items():
                if desc:
                    lines.append(f"◆ {name}：{desc}")

    # 环境状态
    if state.get('environment'):
        env = state['environment']
        lines.append("")
        lines.append("【环境状态】")
        if env.get('current_scene'): lines.append(f"  场景：{env['current_scene']}")
        if env.get('time'): lines.append(f"  时间：{env['time']}")
        if env.get('atmosphere'): lines.append(f"  氛围：{env['atmosphere']}")
        loc = env.get('location', {})
        if loc.get('place'): lines.append(f"  地点：{loc['place']}")
        if loc.get('faction'): lines.append(f"  势力：{loc['faction']}")
        politics = env.get('politics', {})
        if politics:
            if politics.get('regime_pressure'): lines.append(f"  制度压力：{politics['regime_pressure']}")
            if politics.get('social_mood'): lines.append(f"  社会风气：{politics['social_mood']}")
        world_vars = env.get('world_vars', {})
        if world_vars:
            lines.append("  世界观变量：")
            for k, v in world_vars.items():
                if v: lines.append(f"    {k}：{v}")

    lines.append("")
    return "\n".join(lines)
