"""generate_image：编码/落地/错误三态，以及受控读取路径的越界防护。"""

from __future__ import annotations

import base64
from pathlib import Path
from types import SimpleNamespace

from spark.tools import image
from spark.web.routes import resolve_workdir_image

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 20).decode()


class _Resp:
    def __init__(self, status: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status
        self._payload = payload or {}
        self.text = text
        self.content = b""
        self.headers = {"Content-Type": "image/png"}

    def json(self) -> dict:
        if self._payload is None:
            raise ValueError("not json")
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise AssertionError("should not be called")


def _ctx(tmp_path: Path):
    provider = SimpleNamespace(
        base_url="https://images.example/v1",
        api_key="sk-test",
        api_key_env="",
    )
    sandbox = SimpleNamespace(
        root=tmp_path,
        resolve=lambda rel: (tmp_path / rel).resolve(),
    )
    return SimpleNamespace(config=SimpleNamespace(provider=provider), sandbox=sandbox)


def test_generate_image_saves_b64(tmp_path, monkeypatch):
    def fake_post(url, **kwargs):
        assert url == "https://images.example/v1/images/generations"
        assert kwargs["json"]["model"] == "gpt-image-1"
        return _Resp(200, {"data": [{"b64_json": PNG, "revised_prompt": "a cat"}]})

    monkeypatch.setattr(image.httpx, "post", fake_post)
    result = image.generate_image(_ctx(tmp_path), image.GenerateImageArgs(prompt="画一只猫"))

    assert result.ok
    item = result.payload["images"][0]
    saved = tmp_path / item["path"]
    assert saved.is_file()
    assert item["url"].startswith("/api/files?path=")
    assert result.payload["revised_prompt"] == "a cat"


def test_generate_image_reports_http_error(tmp_path, monkeypatch):
    monkeypatch.setattr(image.httpx, "post", lambda *a, **k: _Resp(404, text="no such model"))
    result = image.generate_image(_ctx(tmp_path), image.GenerateImageArgs(prompt="x"))
    assert not result.ok
    assert "404" in result.payload["error"]


def test_generate_image_downloads_url(tmp_path, monkeypatch):
    class _Download(_Resp):
        def __init__(self):
            super().__init__(200)
            self.content = b"\x89PNG" + b"y" * 20
            self.headers = {"Content-Type": "image/jpeg"}

    monkeypatch.setattr(image.httpx, "post", lambda *a, **k: _Resp(200, {"data": [{"url": "https://cdn.example/a.jpg"}]}))
    monkeypatch.setattr(image.httpx, "get", lambda *a, **k: _Download())
    result = image.generate_image(_ctx(tmp_path), image.GenerateImageArgs(prompt="x"))
    assert result.ok
    path = tmp_path / result.payload["images"][0]["path"]
    assert path.suffix == ".jpg"
    assert path.is_file()


def test_edit_image_uploads_source_and_saves(tmp_path, monkeypatch):
    (tmp_path / "input.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"source")

    def fake_post(url, **kwargs):
        assert url == "https://images.example/v1/images/edits"
        assert kwargs["data"]["prompt"] == "把背景换成海边"
        assert kwargs["data"]["model"] == "gpt-image-1"
        name, raw, mime = kwargs["files"]["image"]
        assert name == "input.png"
        assert raw.startswith(b"\x89PNG")
        assert mime == "image/png"
        assert "mask" not in kwargs["files"]
        assert kwargs["headers"]["Authorization"] == "Bearer sk-test"
        return _Resp(200, {"data": [{"b64_json": PNG, "revised_prompt": "seaside"}]})

    monkeypatch.setattr(image.httpx, "post", fake_post)
    result = image.edit_image(
        _ctx(tmp_path),
        image.EditImageArgs(prompt="把背景换成海边", image_path="input.png"),
    )

    assert result.ok
    assert result.payload["source"] == "input.png"
    assert result.payload["images"][0]["url"].startswith("/api/files?path=")
    saved = tmp_path / result.payload["images"][0]["path"]
    assert saved.is_file()


def test_edit_image_uploads_png_mask(tmp_path, monkeypatch):
    (tmp_path / "input.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"source")
    (tmp_path / "mask.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"mask")

    def fake_post(url, **kwargs):
        assert url == "https://images.example/v1/images/edits"
        name, raw, mime = kwargs["files"]["mask"]
        assert name == "mask.png"
        assert raw.startswith(b"\x89PNG")
        assert mime == "image/png"
        return _Resp(200, {"data": [{"b64_json": PNG}]})

    monkeypatch.setattr(image.httpx, "post", fake_post)
    result = image.edit_image(
        _ctx(tmp_path),
        image.EditImageArgs(
            prompt="局部重绘", image_path="input.png", mask_path="mask.png"
        ),
    )

    assert result.ok
    assert result.payload["mask"] == "mask.png"


def test_edit_image_requires_workspace_file(tmp_path, monkeypatch):
    monkeypatch.setattr(image.httpx, "post", lambda *a, **k: _Resp(200, {"data": [{"b64_json": PNG}]}))
    result = image.edit_image(
        _ctx(tmp_path),
        image.EditImageArgs(prompt="x", image_path="missing.png"),
    )
    assert not result.ok
    assert "不存在" in result.payload["error"]


def test_edit_image_mask_must_be_png(tmp_path, monkeypatch):
    (tmp_path / "input.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "mask.jpg").write_bytes(b"\xff\xd8\xff")
    monkeypatch.setattr(image.httpx, "post", lambda *a, **k: _Resp(200, {"data": [{"b64_json": PNG}]}))
    result = image.edit_image(
        _ctx(tmp_path),
        image.EditImageArgs(
            prompt="x", image_path="input.png", mask_path="mask.jpg"
        ),
    )
    assert not result.ok
    assert "PNG" in result.payload["error"]


def test_resolve_workdir_image_blocks_traversal(tmp_path):
    images = tmp_path / ".spark" / "images"
    images.mkdir(parents=True)
    good = images / "ok.png"
    good.write_bytes(b"png")
    (tmp_path / "secret.txt").write_text("nope")

    assert resolve_workdir_image(tmp_path, ".spark/images/ok.png") == good
    assert resolve_workdir_image(tmp_path, "../secret.txt") is None
    assert resolve_workdir_image(tmp_path, ".spark/images/../../secret.txt") is None
    # 绝对路径只要仍在 images 目录内就允许；越界仍拒绝。
    assert resolve_workdir_image(tmp_path, str(good)) == good
    assert resolve_workdir_image(tmp_path, str(tmp_path / "secret.txt")) is None
    assert resolve_workdir_image(tmp_path, ".spark/images/missing.png") is None
