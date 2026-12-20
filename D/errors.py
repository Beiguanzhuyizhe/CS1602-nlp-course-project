"""Locate investigation failures without printing credential values."""
from pathlib import Path
import os
import sys

from paths import REPO, rel
from credentials import read_key


HINTS = {
    "cache_miss": "离线缓存缺少对应响应。请确认 --cache / --discovery-cache 与材料版本一致，不要把缺失记成未知结论。",
    "cache integrity failure": "缓存正文与记录的哈希不一致。请重新解压原包，禁止跳过校验。",
    "A discovery incomplete": "学者发现未完成。检查姓名、机构、主页配置和 A 的缓存或网络。",
    "B snapshot does not match selected A edges": "B 包候选边与本次 A 筛选不一致。请换用匹配的 --spec 与 B 包。",
    "Local-only package cannot use external services": "含授权来源的包不能走在线模型或向量接口。",
    "Choose a fresh root or resume the same experiment": "输出目录已有不同配置。请换新目录，或使用相同配置加 --resume。",
    "Cannot change discovery input on resume": "续跑时不能更换学者配置。",
    "Experimental findings cannot be published": "关闭模型、校验、贡献匹配或复核后只保留实验中间文件，不能导出正式报告。",
}


def credential_status(name):
    env_name = name + "_API_KEY_FILE"
    direct = os.environ.get(name + "_API_KEY", "").strip()
    raw = os.environ.get(env_name, "").strip()
    if direct:
        try:
            read_key(name)
            readable = True
        except ValueError:
            readable = False
        return dict(name=name + "_API_KEY", configured=True, exists=True, readable=readable,
                    hint="已配置会话凭据" if readable else "会话凭据格式无效。")
    if not raw:
        return dict(name=env_name, configured=False, exists=False, readable=False,
                    hint="未设置。复制 D/.env.example，把值写成仓库外密钥文件路径。")
    path = Path(raw)
    exists = path.is_file()
    readable = False
    if exists:
        try:
            read_key(name)
            readable = True
        except (OSError, ValueError):
            readable = False
    hint = "已配置路径（格式已检查，在线认证需单独验证）" if exists and readable else "路径已设置，但文件不存在、不可读或密钥格式无效。"
    return dict(name=env_name, configured=True, exists=exists, readable=readable,
                path=rel(path) if path.is_absolute() and str(path).startswith(str(REPO)) else path.name,
                hint=hint)


def explain(exc, stage="investigate"):
    text = str(exc).strip() or type(exc).__name__
    hint = HINTS.get(text)
    if isinstance(exc, KeyError) and "API_KEY_FILE" in text:
        hint = "缺少凭据环境变量。在线模式需要 DEEPSEEK_API_KEY_FILE 与 EMBEDDING_API_KEY_FILE，值为仓库外文件路径。"
    elif isinstance(exc, FileNotFoundError):
        missing = getattr(exc, "filename", None) or text
        hint = "找不到文件：" + rel(missing) + "。请从仓库根目录运行，并确认相对路径。"
    elif isinstance(exc, LookupError) and "cache_miss" in text:
        hint = HINTS["cache_miss"]
    elif "GROBID" in text or "8070" in text:
        hint = "GROBID 不可用。全新 PDF 解析需要本机 http://localhost:8070；离线回放已有 B 包时不需要。"
    elif not hint:
        hint = "查看上方阶段与相对路径。不要把失败步骤改写成新的语义结论。"
    lines = [
        "ERROR stage=" + stage,
        "type=" + type(exc).__name__,
        "detail=" + text[:300],
        "hint=" + hint,
        "cwd_repo=" + rel(Path.cwd()),
    ]
    return "\n".join(lines)


def abort(exc, stage="investigate", code=1):
    print(explain(exc, stage), file=sys.stderr)
    raise SystemExit(code)
