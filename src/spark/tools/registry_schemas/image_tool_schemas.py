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
    ]
