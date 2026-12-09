"""
模型服务 - llama.cpp / Ollama / OpenAI 兼容 API 调用
"""
import os
import requests
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ==================== 服务类型默认配置 ====================
# API Key 一律从环境变量读,代码里不存明文
# 优先级:界面上明确填的 key > 对应服务的环境变量
SERVICE_DEFAULTS = {
    'minimax': {
        'endpoint': 'https://api.minimaxi.com/anthropic/v1',
        'api_key_env': 'MINIMAX_API_KEY',
        'default_model': 'MiniMax-M2.7',
    },
    'openai': {
        'endpoint': 'https://api.openai.com/v1',
        'api_key_env': 'OPENAI_API_KEY',
        'default_model': 'gpt-4o-mini',
    },
}

# 兜底:界面上没填 key 时依次尝试这两个环境变量
FALLBACK_API_KEY_ENVS = ('MINIMAX_API_KEY', 'OPENAI_API_KEY')


def resolve_api_key(model_service_info: dict, service_type: str = '') -> str:
    """
    取 API Key。

    顺序:环境变量 > 界面/配置里填的值。
    环境变量优先是因为远端 key 不该以明文形式落到任何文件里,
    统一由本机环境变量提供(MINIMAX_API_KEY / OPENAI_API_KEY)。

    注意不能用 model_service_info.get('apiKey', env_value) ——
    字典里存了空字符串时 .get() 不会走默认值,环境变量就永远读不到。
    """
    env_name = SERVICE_DEFAULTS.get(service_type, {}).get('api_key_env')
    if env_name:
        value = (os.environ.get(env_name) or '').strip()
        if value:
            return value

    key = (model_service_info.get('apiKey') or '').strip()
    if key:
        return key

    # 兜底:另一个服务的环境变量
    for env_name in FALLBACK_API_KEY_ENVS:
        value = (os.environ.get(env_name) or '').strip()
        if value:
            return value
    return ''


def resolve_endpoint(model_service_info: dict, service_type: str = '') -> str:
    """取 API endpoint:优先用配置里的,否则用该服务类型的默认值"""
    endpoint = (model_service_info.get('endpoint') or '').strip()
    if endpoint:
        return endpoint
    return SERVICE_DEFAULTS.get(service_type, {}).get('endpoint', '')


def resolve_default_model(service_type: str) -> str:
    return SERVICE_DEFAULTS.get(service_type, {}).get('default_model', 'default')


# ==================== 底层生成函数 ====================

def request_timeout(max_tokens: int) -> int:
    """
    按 token 数估算超时时间。

    固定 300 秒不够 —— 本地大模型跑 10000 tokens 的正文经常要好几分钟,
    会在生成到一半时被 requests 掐断,报 "Read timed out"。
    估算基准:约 10 tokens/秒,再留 60 秒余量。
    环境变量 NOVEL_REQUEST_TIMEOUT 可以强制指定。
    """
    override = os.environ.get('NOVEL_REQUEST_TIMEOUT')
    if override:
        try:
            return int(override)
        except ValueError:
            logger.warning(f"NOVEL_REQUEST_TIMEOUT 不是整数: {override}")
    return min(max(120, int(max_tokens / 10) + 60), 3600)


def generate_llama(prompt: str, host: str, port: int, model: str,
                  temperature: float, top_p: float, max_tokens: int,
                  system: str = '') -> str:
    """调用 llama.cpp 生成文本（本地模型如 Gemma4）- 使用 OpenAI 兼容格式"""
    url = f"http://{host}:{port}/v1/chat/completions"
    headers = {"Content-Type": "application/json"}
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "top_p": top_p,
        "max_tokens": max_tokens,
        "stream": False
    }
    resp = requests.post(url, json=payload, headers=headers,
                           timeout=request_timeout(max_tokens))
    resp.raise_for_status()
    result = resp.json()
    # 优先取 content，没有则取 reasoning_content
    content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
    if not content:
        content = result.get("choices", [{}])[0].get("message", {}).get("reasoning_content", "")
    return content


def generate_ollama(prompt: str, host: str, port: int, model: str,
                    temperature: float, top_p: float, max_tokens: int,
                    system: str = '') -> str:
    """调用 Ollama 生成文本"""
    url = f"http://{host}:{port}/api/generate"
    # 构建完整提示词
    full_prompt = prompt
    if system:
        full_prompt = f"{system}\n\n{prompt}"
    payload = {
        "prompt": full_prompt,
        "model": model,
        "options": {
            "temperature": temperature,
            "top_p": top_p,
            "num_predict": max_tokens
        },
        "stream": False
    }
    resp = requests.post(url, json=payload, timeout=request_timeout(max_tokens))
    resp.raise_for_status()
    return resp.json().get("response", "")


def generate_openai_compat(prompt: str, base_url: str, api_key: str,
                          model: str, temperature: float, top_p: float,
                          max_tokens: int, system: str = '') -> str:
    """调用 OpenAI 兼容 API（MiniMax、Azure OpenAI 等）"""
    base = (base_url or '').rstrip('/')
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }

    # Anthropic 兼容（MiniMax /v1/messages）
    # 注意：Anthropic 协议里 system 是顶层字段，塞进 messages 会被服务端拒绝
    if 'anthropic' in base:
        headers["anthropic-version"] = "2023-06-01"
        url = f"{base}/messages"
        payload = {
            "model": model or "MiniMax-M2.7",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens
        }
        if system:
            payload["system"] = system
    else:
        # 标准 OpenAI 格式
        url = f"{base}/chat/completions"
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": model or "gpt-4o-mini",
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens
        }

    resp = requests.post(url, json=payload, headers=headers,
                           timeout=request_timeout(max_tokens))
    resp.raise_for_status()
    result = resp.json()

    if 'choices' in result:
        message = result['choices'][0].get('message', {})
        return message.get('content') or message.get('reasoning_content') or ''
    elif 'content' in result:
        # Anthropic 格式：提取所有 text 类型的 block，忽略 thinking
        texts = []
        for block in result['content']:
            if isinstance(block, dict) and block.get('type') == 'text':
                texts.append(block.get('text', ''))
        return '\n'.join(texts)
    raise Exception(f"Unexpected response format: {result}")


def generate_lmstudio(prompt: str, host: str, port: int, model: str,
                      temperature: float, top_p: float, max_tokens: int,
                      system: str = '') -> str:
    """调用 LM Studio（OpenAI 兼容 API）"""
    url = f"http://{host}:{port}/v1/chat/completions"
    headers = {"Content-Type": "application/json"}
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    payload = {
        "model": model or "local-model",
        "messages": messages,
        "temperature": temperature,
        "top_p": top_p,
        "max_tokens": max_tokens
    }
    resp = requests.post(url, json=payload, headers=headers,
                           timeout=request_timeout(max_tokens))
    resp.raise_for_status()
    result = resp.json()
    if 'choices' in result:
        return result['choices'][0]['message']['content']
    raise Exception(f"Unexpected LM Studio response: {result}")


def generate(prompt: str, model_service_info: dict,
             temperature: float = 0.7, top_p: float = 0.9,
             max_tokens: int = 8192, system: str = '') -> str:
    """
    按 service_type 统一分发模型调用。

    原来每个调用点各写一份 if/elif,结果 endpoint 和 API Key 的取法都不一样
    (有的读环境变量有的不读,有的把 openai 漏掉落到 llama.cpp 分支)。
    统一到这一个函数,行为才不会分叉。
    """
    service_type = model_service_info.get('type') or 'textgen-webui'
    host = model_service_info.get('host') or '127.0.0.1'
    port = model_service_info.get('port') or 1324
    model = model_service_info.get('model') or ''

    if service_type == 'ollama':
        return generate_ollama(prompt, host, port, model or 'default',
                               temperature, top_p, max_tokens, system=system)

    if service_type in ('minimax', 'openai'):
        api_key = resolve_api_key(model_service_info, service_type)
        if not api_key:
            raise Exception(
                f"未配置 {SERVICE_DEFAULTS.get(service_type, {}).get('api_key_env', 'API Key')},"
                f"请设置环境变量或在界面上填写"
            )
        endpoint = resolve_endpoint(model_service_info, service_type)
        return generate_openai_compat(
            prompt, endpoint, api_key,
            model or resolve_default_model(service_type),
            temperature, top_p, max_tokens, system=system
        )

    if service_type == 'lmstudio':
        return generate_lmstudio(prompt, host, port, model or 'local-model',
                                 temperature, top_p, max_tokens, system=system)

    # textgen-webui / llama.cpp / 未知类型 → OpenAI 兼容接口
    return generate_llama(prompt, host, port, model or 'default',
                          temperature, top_p, max_tokens, system=system)


def detect_openai_compatible(host: str, port: int) -> Optional[dict]:
    """探测 OpenAI 兼容接口(llama.cpp server / LM Studio / textgen-webui)"""
    for path in ('/v1/models', '/models'):
        try:
            url = f"http://{host}:{port}{path}"
            resp = requests.get(url, timeout=5)
            if resp.status_code != 200:
                continue
            data = resp.json()
            models = []
            if isinstance(data, dict):
                for item in data.get('data', []) or []:
                    if isinstance(item, dict) and item.get('id'):
                        models.append(item['id'])
                if not models and data.get('model'):
                    models.append(data['model'])
            if models:
                logger.info(f"检测到 OpenAI 兼容服务: {host}:{port}, 模型: {models}")
                return {"type": "llama.cpp", "host": host, "port": port, "models": models}
        except (requests.RequestException, ValueError):
            continue
    return None


def detect_service(host: str, port: int) -> Optional[dict]:
    """检测服务类型和可用模型"""
    # 1. Ollama 原生接口
    try:
        url = f"http://{host}:{port}/api/tags"
        resp = requests.get(url, timeout=5)
        if resp.status_code == 200:
            models = [m['name'] for m in resp.json().get('models', [])]
            logger.info(f"检测到 Ollama: {host}:{port}, 模型: {models}")
            return {"type": "ollama", "host": host, "port": port, "models": models}
    except (requests.RequestException, ValueError, KeyError):
        pass

    # 2. OpenAI 兼容接口(llama.cpp server / LM Studio / textgen-webui)
    result = detect_openai_compatible(host, port)
    if result:
        return result

    logger.warning(f"无法检测到服务: {host}:{port}")
    return None
