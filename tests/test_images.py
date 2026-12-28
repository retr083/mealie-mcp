import asyncio
import json

import httpx
import pytest

from mealie_mcp import server
from mealie_mcp.mealie import MealieClient


class FakeMealie:
    def __init__(self):
        self.calls = []

    def __call__(self, r):
        self.calls.append((r.method, r.url.path))
        if r.url.path.endswith("/image"):
            self.upload = r.content
        return httpx.Response(200, json={"slug": "soup"})


@pytest.fixture
def fake(monkeypatch):
    f = FakeMealie()

    def client():
        c = MealieClient("http://mealie.test", "t")
        c._http = httpx.AsyncClient(base_url="http://mealie.test", transport=httpx.MockTransport(f))
        return c

    monkeypatch.setattr(server, "mealie", client)
    return f


FILE = {"download_url": "https://files.test/x?sig=1", "file_id": "file_1"}


@pytest.mark.parametrize("args", [{"file": FILE}, {"image_url": FILE["download_url"]}])
def test_image_by_link(fake, args):
    asyncio.run(server.mcp.call_tool("set_recipe_image", {"slug": "soup", **args}))
    assert ("POST", "/api/recipes/soup/image") in fake.calls
    assert json.loads(fake.upload) == {"url": FILE["download_url"]}


def test_image_base64(fake):
    asyncio.run(server.set_recipe_image("soup", image_base64="aGVsbG8=", extension="png"))
    assert b"hello" in fake.upload and b"image.png" in fake.upload


@pytest.mark.parametrize("args", [{}, {"image_url": "https://a.test/x", "image_base64": "aGVsbG8="}])
def test_image_needs_exactly_one_source(fake, args):
    with pytest.raises(ValueError):
        asyncio.run(server.set_recipe_image("soup", **args))
    assert fake.calls == []


def test_image_tool_matches_chatgpt_contract():
    tool = next(t for t in asyncio.run(server.mcp.list_tools()) if t.name == "set_recipe_image")
    wire = tool.model_dump(mode="json", by_alias=True)
    assert wire["_meta"]["openai/fileParams"] == ["file"]
    schema = wire["inputSchema"]
    assert schema["required"] == ["slug"]
    ref = schema["$defs"][schema["properties"]["file"]["$ref"].rsplit("/", 1)[1]]
    assert set(ref["properties"]) == {"download_url", "file_id", "mime_type", "file_name"}
    assert sorted(ref["required"]) == ["download_url", "file_id"]
    assert all(p["type"] == "string" for p in ref["properties"].values())
