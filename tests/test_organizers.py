import asyncio
import json

import httpx
import pytest

from mealie_mcp import server
from mealie_mcp.mealie import MealieClient


class FakeMealie:
    """Just enough of Mealie's API for the organizer tools."""

    def __init__(self):
        self.items = {"tags": [self._item("Dinner", 1)], "categories": [self._item("Main Course", 1)], "tools": [self._item("Dutch Oven", 1)]}
        self.recipe = {"id": "r1", "slug": "soup", "name": "Soup", "tags": [], "recipeCategory": [], "tools": []}
        self.calls = []

    @staticmethod
    def _item(name, n):
        return {"id": f"{name}-{n}", "groupId": "g", "name": name, "slug": name.lower().replace(" ", "-")}

    def __call__(self, r):
        path = r.url.path
        self.calls.append((r.method, path))
        if path.startswith("/api/organizers/"):
            kind = path.rsplit("/", 1)[1]
            if r.method == "GET":
                return httpx.Response(200, json={"items": self.items[kind]})
            item = self._item(json.loads(r.content)["name"], len(self.items[kind]) + 1)
            self.items[kind].append(item)
            return httpx.Response(201, json=item)
        if path == "/api/recipes" and r.method == "POST":
            return httpx.Response(201, json="soup")
        if path == "/api/recipes/create/url":
            return httpx.Response(201, json="soup")
        if r.method == "PATCH":
            self.recipe.update(json.loads(r.content))
        return httpx.Response(200, json=self.recipe)

    def posted(self, kind):
        return self.calls.count(("POST", f"/api/organizers/{kind}"))


@pytest.fixture
def fake(monkeypatch):
    f = FakeMealie()

    def client():
        c = MealieClient("http://mealie.test", "t")
        c._http = httpx.AsyncClient(base_url="http://mealie.test", transport=httpx.MockTransport(f))
        return c

    monkeypatch.setattr(server, "mealie", client)
    return f


@pytest.mark.parametrize("tool,kind,existing", [
    (server.set_recipe_tags, "tags", "Dinner"),
    (server.set_recipe_categories, "categories", "Main Course"),
    (server.set_recipe_kitchen_tools, "tools", "Dutch Oven"),
])
def test_add_create_keep_remove(fake, tool, kind, existing):
    # Existing one matched in another case, new one created once.
    assert asyncio.run(tool("soup", add=[existing.upper(), "Quick", "quick", " "])) == [existing, "Quick"]
    assert fake.posted(kind) == 1
    # Others are kept, and adding again changes nothing.
    assert asyncio.run(tool("soup", add=["Quick"])) == [existing, "Quick"]
    assert fake.posted(kind) == 1
    assert asyncio.run(tool("soup", remove=["quick"])) == [existing]
    assert all(fake.recipe[field] == [] for k, field in server._RECIPE_FIELDS.items() if k != kind)
    with pytest.raises(ValueError):
        asyncio.run(tool("soup", add=[" "]))


def test_create_and_import_with_organizers(fake):
    out = asyncio.run(server.create_recipe("Soup", ["water"], ["boil"], tags=["dinner"], categories=["Soups"], kitchen_tools=["Whisk"]))
    assert (out["tags"], out["categories"], out["tools"]) == (["Dinner"], ["Soups"], ["Whisk"])
    out = asyncio.run(server.import_recipe_from_url("https://x.test", tags=["New"], categories=["main course"], kitchen_tools=["dutch oven"]))
    assert (out["tags"], out["categories"], out["tools"]) == (["Dinner", "New"], ["Soups", "Main Course"], ["Whisk", "Dutch Oven"])


@pytest.mark.parametrize("existing,asked", [
    ("Kid-Friendly", "kid friendly"), ("Creme Brulee", "Crème Brûlée"), ("Mac & Cheese", "Mac Cheese"), ("🔥", "🔥"),
])
def test_same_slug_is_the_same_item(fake, existing, asked):
    fake.items["tags"] = [fake._item(existing, 1)]
    assert asyncio.run(server.set_recipe_tags("soup", add=[asked])) == [existing]
    assert fake.posted("tags") == 0
    assert asyncio.run(server.set_recipe_tags("soup", remove=[asked])) == []


def test_different_symbols_stay_different(fake):
    assert asyncio.run(server.set_recipe_tags("soup", add=["🔥", "🌶"])) == ["🔥", "🌶"]


def test_create_organizers_without_recipe(fake):
    out = asyncio.run(server.create_organizers(tags=["dinner"], kitchen_tools=["Whisk", "whisk"]))
    assert out == {"tags": ["Dinner"], "categories": [], "kitchen_tools": ["Whisk", "Whisk"]}
    assert (fake.posted("tags"), fake.posted("categories"), fake.posted("tools")) == (0, 0, 1)
    assert not any("/recipes" in path for _, path in fake.calls)
    assert asyncio.run(server.list_kitchen_tools()) == ["Dutch Oven", "Whisk"]
    with pytest.raises(ValueError):
        asyncio.run(server.create_organizers(tags=[" "]))


def test_create_without_organizers_leaves_them_alone(fake):
    asyncio.run(server.create_recipe("Soup", ["water"], ["boil"]))
    assert not any("organizers" in path for _, path in fake.calls)
