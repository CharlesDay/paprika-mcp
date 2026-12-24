import asyncio
import gzip
import json
import os
import sys
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

import paprika
from paprika import Paprika, PaprikaError, PantryFields, RecipeFields

UID = "12345678-1234-4234-8234-123456789ABC"


def uploaded(request):
    data = request.content.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
    return json.loads(gzip.decompress(data))


def client(handler):
    return Paprika("test-token", transport=httpx.MockTransport(handler))


def test_recipe_update_preserves_unknown_fields_and_checks_hash():
    writes = []
    original = dict(uid=UID, hash="old", name="Soup", photo="photo.jpg", categories=["Lunch"], future_field={"keep": 1})

    def handler(request):
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.method == "GET":
            return httpx.Response(200, json={"result": original})
        writes.append(uploaded(request))
        return httpx.Response(200, json={"result": True})

    api = client(handler)
    with pytest.raises(PaprikaError, match="changed"):
        api.update_recipe(UID, RecipeFields(notes="New note"), "stale")
    assert not writes
    api.update_recipe(UID, RecipeFields(notes="New note"), "old")
    assert writes[0]["photo"] == "photo.jpg"
    assert writes[0]["future_field"] == {"keep": 1}
    assert writes[0]["categories"] == ["Lunch"]
    assert writes[0]["notes"] == "New note"
    assert len(writes[0]["hash"]) == 64 and writes[0]["hash"] != "old"


def test_create_recipe_payload():
    writes = []

    def handler(request):
        record = uploaded(request)
        assert request.url.path == f"/api/v2/sync/recipe/{record['uid']}/"
        writes.append(record)
        return httpx.Response(200, json={"result": True})

    api = client(handler)
    with pytest.raises(ValueError):
        api.create_recipe(RecipeFields(name="Soup"))
    assert not writes
    result = api.create_recipe(RecipeFields(name="Soup", ingredients="1 cup water", directions="Heat."))
    assert result["saved"] and result["uid"] == writes[0]["uid"]
    assert writes[0]["photo"] == "" and writes[0]["in_trash"] is False


def test_pantry_patch_preserves_fields_and_clears_expiry():
    writes = []
    original = dict(uid=UID, ingredient="Beans", quantity="3 cans", notes="Keep", in_stock=True,
                    expiration_date="2027-01-01 00:00:00", has_expiration=True, future_field=42)

    def handler(request):
        assert request.url.path == "/api/v3/sync/pantry/"
        if request.method == "GET":
            return httpx.Response(200, json={"result": [original]})
        writes.extend(uploaded(request))
        return httpx.Response(200, json={"result": True})

    api = client(handler)
    api.update_pantry(UID, PantryFields(quantity="2 cans", expiration_date=None))
    assert writes[0]["quantity"] == "2 cans"
    assert writes[0]["future_field"] == 42 and writes[0]["notes"] == "Keep"
    assert writes[0]["expiration_date"] is None and writes[0]["has_expiration"] is False
    with pytest.raises(PaprikaError, match="not found"):
        api.update_pantry("00000000-0000-4000-8000-000000000000", PantryFields(in_stock=False))
    assert len(writes) == 1


def test_add_pantry_dates_and_defaults():
    writes = []

    def handler(request):
        writes.extend(uploaded(request))
        return httpx.Response(200, json={"result": True})

    client(handler).add_pantry(PantryFields(ingredient="Milk", quantity="1 litre", expiration_date="2027-01-01"))
    assert writes[0]["expiration_date"] == "2027-01-01 00:00:00"
    assert writes[0]["has_expiration"] is True and writes[0]["in_stock"] is True
    assert writes[0]["location_uid"] is None


def test_search_cache_refresh_and_filter():
    calls = []
    revision = ["first"]

    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/recipes/"):
            return httpx.Response(200, json={"result": [{"uid": UID, "hash": revision[0]}]})
        return httpx.Response(200, json={"result": {"uid": UID, "name": "Bean soup", "ingredients": "Tomatoes", "hash": revision[0]}})

    api = client(handler)
    assert api.search_recipes("soup tomatoes")["total"] == 1
    assert api.search_recipes("chicken")["total"] == 0
    assert len(calls) == 3  # two index reads, one detail fetch
    revision[0] = "changed"
    api.search_recipes()
    assert len(calls) == 5


@pytest.mark.parametrize("status,body", [(401, {}), (500, {}), (200, {"error": "secret"}), (200, {"result": False})])
def test_errors_do_not_leak_or_retry(status, body):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, json=body)

    with pytest.raises(PaprikaError) as error:
        client(handler).post("pantry", [])
    assert "secret" not in str(error.value) and "test-token" not in str(error.value)
    assert len(calls) == 1


def test_timeout_marks_write_as_uncertain():
    def handler(request):
        raise httpx.ReadTimeout("secret data", request=request)

    with pytest.raises(PaprikaError, match="outcome is unknown"):
        client(handler).post("pantry", [])


def test_validation_rejects_protected_fields_and_bad_values():
    for data in ({"uid": UID}, {"name": " "}, {"rating": 7}, {"rating": True}):
        with pytest.raises(ValidationError):
            RecipeFields(**data)
    with pytest.raises(ValidationError):
        PantryFields(expiration_date="tomorrow")
    with pytest.raises(ValueError):
        paprika.uid("../../account/login")


def test_login_and_private_token_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(paprika, "TOKEN_FILE", tmp_path / "private" / "token.json")
    monkeypatch.delenv("PAPRIKA_TOKEN", raising=False)

    def handler(request):
        assert request.url.path == "/api/v1/account/login/"
        assert "authorization" not in request.headers
        assert b"email" in request.content and b"password" in request.content
        return httpx.Response(200, json={"result": {"token": "test-token"}})

    token = client(handler).login("test@example.com", "test-password")
    paprika.save_token(token)
    assert paprika.read_token() == "test-token"
    assert paprika.TOKEN_FILE.stat().st_mode & 0o777 == 0o600
    assert paprika.TOKEN_FILE.parent.stat().st_mode & 0o777 == 0o700
    assert "test-password" not in paprika.TOKEN_FILE.read_text()


def test_mcp_stdio_handshake_and_validation():
    async def run():
        params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).parents[1] / "server.py")],
                                       env={"PATH": os.environ["PATH"]})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) == 10
                by_name = {tool.name: tool for tool in tools}
                assert by_name["get_pantry"].annotations.readOnlyHint is True
                assert by_name["update_recipe"].annotations.destructiveHint is True
                result = await session.call_tool("update_recipe", {"recipe_uid": UID, "changes": {"uid": UID}, "expected_hash": "old"})
                assert result.isError  # rejected without a network call

    asyncio.run(run())
