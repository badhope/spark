import pytest

from spark.models import ChatMessage
from spark.providers.mock import MockProvider


@pytest.mark.asyncio
async def test_mock_write_tool_call_enables_approval_demo() -> None:
    provider = MockProvider()
    deltas = [
        d
        async for d in provider.stream(
            [ChatMessage(role="user", content="create file report.md")], []
        )
    ]
    call = deltas[0].tool_call
    assert call is not None
    assert call.name == "write_file"
    assert call.arguments["path"] == "mock-note.txt"
    assert "Mock write tool" in call.arguments["content"]
