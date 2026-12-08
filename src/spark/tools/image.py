"""会话内图片生成与编辑：走 OpenAI 兼容的 ``/images/*`` 端点。

产物落在 ``<workdir>/.spark/images``，返回相对路径与受控读取 URL；前端在工具卡里
直接渲染。文本模型与图片模型分开：默认 ``gpt-image-1``，可用参数或
``SPARK_IMAGE_MODEL`` 覆盖，避免拿对话模型去撞图片接口。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from spark.errors import PathEscapeError
from spark.models import ToolResult

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "gpt-image-1"
_DEFAULT_SIZE = "1024x1024"
_MAX_INPUT_BYTES = 20 * 1024 * 1024
_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class GenerateImageArgs(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    size: str = ""
    model: str = ""


class EditImageArgs(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    image_path: str = Field(..., min_length=1, description="工作区内的源图片路径")
    mask_path: str = ""
    size: str = ""
    model: str = ""


def _image_dir(root: Path) -> Path:
    folder = root / ".spark" / "images"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        folder.chmod(0o700)
    except OSError:
        pass
    return folder


def _extension(content_type: str) -> str:
    lowered = (content_type or "").lower()
    if "jpeg" in lowered or "jpg" in lowered:
        return ".jpg"
    if "webp" in lowered:
        return ".webp"
    return ".png"


def _provider(ctx: Any) -> tuple[str, str, str]:
    provider = ctx.config.provider
    base = (provider.base_url or "").rstrip("/")
    api_key = provider.api_key or (
        os.environ.get(provider.api_key_env or "", "") if provider.api_key_env else ""
    )
    model = os.environ.get("SPARK_IMAGE_MODEL") or _DEFAULT_MODEL
    return base, api_key, model


def _auth_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def _read_image(
    sandbox: Any, rel: str, *, field: str, png_only: bool = False
) -> tuple[tuple[str, bytes, str] | None, str]:
    """Read one workspace image and return ``(filename, bytes, mime)``."""
    cleaned = rel.strip()
    if not cleaned:
        return None, f"{field} 不能为空"
    try:
        path = Path(sandbox.resolve(cleaned))
    except PathEscapeError:
        return None, f"{field} 越出工作区：{cleaned}"
    except OSError as exc:
        return None, f"{field} 无法解析：{exc}"
    if not path.is_file():
        return None, f"{field} 不存在或不是文件：{cleaned}"
    suffix = path.suffix.lower()
    if suffix not in _MIME_BY_SUFFIX:
        return None, f"{field} 只支持 PNG/JPEG/WebP：{cleaned}"
    if png_only and suffix != ".png":
        return None, f"{field} 必须是 PNG（OpenAI 遮罩要求）：{cleaned}"
    try:
        size = path.stat().st_size
    except OSError as exc:
        return None, f"{field} 读取失败：{exc}"
    if size > _MAX_INPUT_BYTES:
        return None, f"{field} 超过 20MB 上限：{cleaned}"
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"{field} 读取失败：{exc}"
    return (path.name, raw, _MIME_BY_SUFFIX[suffix]), ""


def _save_image_response(
    response: httpx.Response, ctx: Any, *, prompt: str, model: str
) -> ToolResult:
    if response.status_code >= 400:
        snippet = response.text[:300]
        return ToolResult(
            ok=False,
            payload={
                "error": f"图片接口返回 {response.status_code}：{snippet}",
                "hint": "确认端点支持 /images/generations 与 /images/edits，且模型 id 是图片模型。",
            },
        )
    try:
        item = (response.json().get("data") or [{}])[0]
    except ValueError:
        return ToolResult(ok=False, payload={"error": "图片接口返回的不是 JSON"})

    raw: bytes
    content_type = "image/png"
    if item.get("b64_json"):
        try:
            raw = base64.b64decode(item["b64_json"], validate=True)
        except (binascii.Error, ValueError) as exc:
            return ToolResult(ok=False, payload={"error": f"图片 base64 解码失败：{exc}"})
    elif item.get("url"):
        try:
            download = httpx.get(item["url"], timeout=120)
            download.raise_for_status()
        except httpx.HTTPError as exc:
            return ToolResult(ok=False, payload={"error": f"下载生成结果失败：{exc}"})
        raw = download.content
        content_type = download.headers.get("Content-Type", content_type)
    else:
        return ToolResult(ok=False, payload={"error": "图片接口既没有返回 b64_json 也没有 url"})

    folder = _image_dir(Path(ctx.sandbox.root))
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:10]
    name = f"{int(time.time())}-{digest}{_extension(content_type)}"
    target = folder / name
    target.write_bytes(raw)
    try:
        target.chmod(0o600)
    except OSError:
        pass
    rel = f".spark/images/{name}"
    return ToolResult(
        ok=True,
        payload={
            "prompt": prompt,
            "model": model,
            "images": [{"path": rel, "url": f"/api/files?path={quote(rel)}"}],
            "bytes": len(raw),
            "revised_prompt": item.get("revised_prompt") or "",
        },
    )


def generate_image(ctx: Any, args: GenerateImageArgs) -> ToolResult:
    base, api_key, default_model = _provider(ctx)
    if not base:
        return ToolResult(
            ok=False,
            payload={
                "error": (
                    "当前模型没有配置 base_url，无法调用图片接口；"
                    "到「设置 → 模型」填一个支持 /images/generations 的 OpenAI 兼容端点。"
                )
            },
        )
    model = args.model or default_model
    url = f"{base}/images/generations"
    payload: dict[str, Any] = {
        "model": model,
        "prompt": args.prompt,
        "n": 1,
        "size": args.size or _DEFAULT_SIZE,
        "response_format": "b64_json",
    }
    headers = {"Content-Type": "application/json"}
    headers.update(_auth_headers(api_key))
    try:
        response = httpx.post(url, json=payload, headers=headers, timeout=180)
    except httpx.HTTPError as exc:
        return ToolResult(ok=False, payload={"error": f"图片接口请求失败：{exc}"})
    return _save_image_response(response, ctx, prompt=args.prompt, model=model)


def edit_image(ctx: Any, args: EditImageArgs) -> ToolResult:
    base, api_key, default_model = _provider(ctx)
    if not base:
        return ToolResult(
            ok=False,
            payload={
                "error": (
                    "当前模型没有配置 base_url，无法调用图片接口；"
                    "到「设置 → 模型」填一个支持 /images/edits 的 OpenAI 兼容端点。"
                )
            },
        )
    source, error = _read_image(ctx.sandbox, args.image_path, field="image_path")
    if source is None:
        return ToolResult(ok=False, payload={"error": error})
    mask: tuple[str, bytes, str] | None = None
    if args.mask_path.strip():
        mask, error = _read_image(
            ctx.sandbox, args.mask_path, field="mask_path", png_only=True
        )
        if mask is None:
            return ToolResult(ok=False, payload={"error": error})

    model = args.model or default_model
    url = f"{base}/images/edits"
    data = {
        "model": model,
        "prompt": args.prompt,
        "n": "1",
        "size": args.size or _DEFAULT_SIZE,
        "response_format": "b64_json",
    }
    files: dict[str, tuple[str, bytes, str]] = {"image": source}
    if mask is not None:
        files["mask"] = mask
    try:
        response = httpx.post(
            url,
            data=data,
            files=files,
            headers=_auth_headers(api_key),
            timeout=180,
        )
    except httpx.HTTPError as exc:
        return ToolResult(ok=False, payload={"error": f"图片编辑请求失败：{exc}"})
    result = _save_image_response(response, ctx, prompt=args.prompt, model=model)
    if result.ok:
        result.payload["source"] = args.image_path
        if mask is not None:
            result.payload["mask"] = args.mask_path
    return result


__all__ = ["EditImageArgs", "GenerateImageArgs", "edit_image", "generate_image"]
