from __future__ import annotations

import base64
import mimetypes
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from app.models import PidParams
from data.response_memory import format_response_memory


TUZI_BASE_URL = os.getenv("TUZI_BASE_URL", "https://api.tu-zi.com/v1")
TUZI_API_KEY = os.getenv("TUZI_API_KEY", "sk-h9Oq0H0Wmxg27Zg5dfB2C7XdxIfMPSo40RpVc4TRYxJBawmX")
MODEL = os.getenv("TUZI_VISION_MODEL", "gemini-3-flash-preview")
TIMEOUT_SECONDS = 90
MAX_TOKENS = 800


@dataclass
class TuningResult:
    image_path: Path
    old_params: PidParams
    new_params: PidParams
    raw_text: str
    reason: str = ""


@dataclass
class ResponseJudgement:
    image_path: Path
    satisfied: bool
    improvement: str
    raw_text: str


def latest_response_image(mode: str, workspace_root: Path | None = None) -> Path:
    root = workspace_root or Path.cwd() / "llm_workspace"
    folder = root / mode.lower()
    images = sorted(
        [*folder.glob("*.png"), *folder.glob("*.jpg"), *folder.glob("*.jpeg")],
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if not images:
        raise FileNotFoundError(f"未找到响应曲线图片：{folder}")
    return images[0]


def tune_pid_from_image(
    image_path: Path,
    current: PidParams,
    extra_requirement: str = "",
    response_memory: list[dict[str, Any]] | None = None,
) -> TuningResult:
    text = _post_vision_request(image_path, current, extra_requirement, response_memory)
    new_params = parse_pid_params(text, current)
    return TuningResult(
        image_path=image_path,
        old_params=current,
        new_params=new_params,
        raw_text=text,
        reason=parse_tuning_reason(text),
    )


def judge_response_satisfaction(
    image_path: Path,
    current: PidParams,
    requirement: str = "",
    response_memory: list[dict[str, Any]] | None = None,
) -> ResponseJudgement:
    text = _post_vision_prompt(
        image_path,
        _judgement_prompt(current, requirement, response_memory or []),
        max_tokens=500,
    )
    return ResponseJudgement(
        image_path=image_path,
        satisfied=parse_satisfaction(text),
        improvement=parse_improvement(text),
        raw_text=text,
    )


def parse_satisfaction(text: str) -> bool:
    match = re.search(r"Satisfied\s*[:：=]\s*(yes|no|true|false|是|否|满足|不满足)", text, flags=re.IGNORECASE)
    if not match:
        return False
    value = match.group(1).strip().lower()
    return value in {"yes", "true", "是", "满足"}


def parse_improvement(text: str) -> str:
    match = re.search(r"Improvement\s*[:：=]\s*(.+)", text, flags=re.IGNORECASE)
    if match:
        return match.group(1).strip()
    match = re.search(r"改进要求\s*[:=：]\s*(.+)", text)
    if match:
        return match.group(1).strip()
    return "请根据曲线继续减小超调、缩短调节时间并降低稳态误差。"


def parse_tuning_reason(text: str) -> str:
    match = re.search(r"Reason\s*[:：]\s*(.+)", text, flags=re.IGNORECASE)
    if match:
        return match.group(1).strip().splitlines()[0]
    match = re.search(r"原因\s*[:：=]\s*(.+)", text)
    if match:
        return match.group(1).strip().splitlines()[0]
    return ""


def parse_pid_params(text: str, fallback: PidParams) -> PidParams:
    return PidParams(
        kp=_find_number(text, "Kp", fallback.kp),
        ki=_find_number(text, "Ki", fallback.ki),
        kd=_find_number(text, "Kd", fallback.kd),
        sample_time_s=fallback.sample_time_s,
        integral_separation_threshold=_find_number(
            text,
            "IntegralThreshold",
            fallback.integral_separation_threshold,
            aliases=("Integral_Threshold", "Threshold", "Epsilon", "积分分离阈值"),
        ),
        output_min=fallback.output_min,
        output_max=fallback.output_max,
    )


def _find_number(text: str, name: str, default: float, aliases: tuple[str, ...] = ()) -> float:
    names = (name, *aliases)
    for item in names:
        pattern = rf"{re.escape(item)}\s*[:=：]\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return float(match.group(1))
    return float(default)


def _post_vision_request(
    image_path: Path,
    current: PidParams,
    extra_requirement: str = "",
    response_memory: list[dict[str, Any]] | None = None,
) -> str:
    return _post_vision_prompt(
        image_path,
        _prompt(current, extra_requirement, response_memory),
        max_tokens=MAX_TOKENS,
    )


def _post_vision_prompt(image_path: Path, prompt: str, max_tokens: int = MAX_TOKENS) -> str:
    if not TUZI_API_KEY.strip():
        raise RuntimeError("TUZI_API_KEY is required.")

    payload = {
        "model": MODEL,
        "stream": False,
        "max_tokens": max_tokens,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": _image_data_url(image_path)}},
                ],
            }
        ],
    }
    response = requests.post(
        f"{TUZI_BASE_URL.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {TUZI_API_KEY.strip()}", "Content-Type": "application/json"},
        json=payload,
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    data = response.json()
    text = _extract_chat_text(data)
    if not text:
        raise RuntimeError("大模型没有返回可解析文本。")
    return text


def _judgement_prompt(
    current: PidParams,
    requirement: str = "",
    response_memory: list[dict[str, Any]] | None = None,
) -> str:
    extra = requirement.strip() or "100s 内稳定，稳态误差小于 2%，尽量减小超调并避免控制输出剧烈振荡。"
    memory_text = format_response_memory(response_memory or [])
    return f"""
你是过程控制课程设计的 PID 响应曲线评估助手。图片中包含单回路流量控制的 SP/PV 阶跃响应曲线、
超调量、5% 误差带调节时间以及当前 PID 参数。控制器类型为积分分离 PID。

请判断当前曲线是否满足以下调参要求：
{extra}

当前 PID 参数：
Kp={current.kp}
Ki={current.ki}
Kd={current.kd}
T={current.sample_time_s}
IntegralThreshold={current.integral_separation_threshold}

以下是最近最多 5 次历史阶跃响应记忆，包含当时的响应前阀门开度、阶跃设定值 SP、Kp、Ki、Kd、积分分离阈值、超调量和调节时间。
请结合历史数据和当前图片判断趋势，输出给下一轮 PID 调参模型使用的改进要求：
{memory_text}

必须严格按以下固定格式输出：
AGENT_JUDGEMENT
Satisfied: yes 或 no
Improvement: <如果不满足，写给下一轮 PID 调参模型的明确改进要求；如果满足，写“无需改进”>
Reason: <简短中文原因>
""".strip()


def _prompt(
    current: PidParams,
    extra_requirement: str = "",
    response_memory: list[dict[str, Any]] | None = None,
) -> str:
    extra = extra_requirement.strip()
    extra_block = f"\n用户额外调参要求：\n{extra}\n" if extra else ""
    memory_text = format_response_memory(response_memory or [])
    return f"""
你是过程控制课程设计的 PID 整定助手。图片中包含单回路流量控制的 SP/PV 响应曲线以及当前 PID 参数。
控制器类型必须保持为：积分分离 PID 控制器。

请根据响应曲线判断超调、调节时间、稳态误差和振荡趋势，只给出新的 Kp、Ki、Kd 和 IntegralThreshold。
除 Kp、Ki、Kd、IntegralThreshold 外，其他参数一律不允许修改；T、输出上下限等参数必须保持当前值。
当前参数：
Kp={current.kp}
Ki={current.ki}
Kd={current.kd}
T={current.sample_time_s}（固定不修改）
IntegralThreshold={current.integral_separation_threshold}
{extra_block}

以下是最近最多 5 次历史阶跃响应记忆，来自 memery.json，包含当时的响应前阀门开度、阶跃设定值 SP、Kp、Ki、Kd、积分分离阈值、超调量和调节时间。
请参考这些历史数据判断“哪些参数变化带来了更好或更差的响应”，避免重复历史上效果较差的调参方向：
{memory_text}

必须严格按以下固定格式输出，数字只写阿拉伯数字：
PID_TUNING_RESULT
Kp: <number>
Ki: <number>
Kd: <number>
IntegralThreshold: <number>
Reason: <brief reason in Chinese>
""".strip()


def _image_data_url(path: Path) -> str:
    image_base64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{_guess_mime_type(path)};base64,{image_base64}"


def _guess_mime_type(path: Path) -> str:
    mime_type, _ = mimetypes.guess_type(str(path))
    if mime_type and mime_type.startswith("image/"):
        return mime_type
    return "image/png"


def _extract_chat_text(response: dict[str, Any]) -> str:
    chunks: list[str] = []
    for choice in response.get("choices", []):
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            chunks.append(content.strip())
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    text = part.get("text")
                    if isinstance(text, str) and text.strip():
                        chunks.append(text.strip())
    return "\n".join(chunks).strip()
