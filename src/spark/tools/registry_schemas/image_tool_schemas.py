"""Tool schema builder image_tool_schemas."""

from __future__ import annotations

from typing import Any

from spark.tools import image
from spark.tools.registry_base import _schema_from_model


def image_tool_schemas() -> list[dict[str, Any]]:
    return [
        _schema_from_model(
            "generate_image",
            "Generate an image from a text prompt via the configured OpenAI-compatible "
            "/images/generations endpoint. The generated file is saved under .spark/images "
            "and returned with a URL the chat UI renders inline. Use when the user asks to "
            "draw, design, or generate a picture; do not use it to describe images.",
            image.GenerateImageArgs,
            descriptions={
                "prompt": "what to draw; include style, subject, composition",
                "size": "e.g. 1024x1024 (default), 1536x1024",
                "model": "image model id; defaults to gpt-image-1 or SPARK_IMAGE_MODEL",
            },
        ),
        _schema_from_model(
            "edit_image",
            "Edit an existing image from the workspace via the configured "
            "OpenAI-compatible /images/edits endpoint. Use when the user asks to "
            "modify, restyle, remove or add objects in a picture; image_path must "
            "point to a PNG/JPEG/WebP file inside the workdir or an extra root. "
            "The edited result is saved under .spark/images and rendered inline.",
            image.EditImageArgs,
            descriptions={
                "prompt": "what to change; describe the desired result, not the whole image",
                "image_path": "workspace path to the source image (PNG/JPEG/WebP, <=20MB)",
                "mask_path": "optional PNG mask inside the workspace; transparent areas are edited",
                "size": "e.g. 1024x1024 (default), 1536x1024",
                "model": "image model id; defaults to gpt-image-1 or SPARK_IMAGE_MODEL",
            },
        ),
    ]
