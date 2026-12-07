"""纯文本工具（零依赖）。

单独成模块的原因：``spark.memory.store`` 的分词器被记忆与知识库共用，但从
memory 导入会连带拉起 chromadb —— 每轮对话都付一次 1.5s 的导入成本，ACP /
CLI 这种短生命周期进程尤其明显。这里只放纯函数，谁都能用。
"""

from __future__ import annotations

import re


def tokenize(text: str) -> list[str]:
    """英文按词、中文按 bigram 切分。

    中文没有空格，按字切会让 "鉴权" 与 "鉴" 同权重、按词切又需要词典；
    bigram 是零依赖下检索效果与成本最平衡的方案。
    """
    tokens: list[str] = []
    for raw in re.findall(r"[a-zA-Z0-9_]+|[一-鿿]+", text.lower()):
        if raw.isascii():
            if len(raw) > 1:
                tokens.append(raw)
        else:
            if len(raw) == 1:
                tokens.append(raw)
            else:
                tokens.extend(raw[i : i + 2] for i in range(len(raw) - 1))
    return tokens


def render_budgeted_block(
    tag: str, intro: str, pieces: list[str], max_chars: int
) -> str:
    """把若干片段包进 ``<tag>`` 并做字符预算截断。

    知识库注入与语义代码索引注入共用同一算法：空结果返回空串、按顺序
    累加直到超预算、超出即停（不切断单条片段，避免半句上下文）。
    """
    if not pieces:
        return ""
    lines = [f"<{tag}>", intro]
    used = 0
    for piece in pieces:
        if used + len(piece) > max_chars:
            break
        lines.append(piece)
        used += len(piece)
    lines.append(f"</{tag}>")
    return "\n".join(lines)
