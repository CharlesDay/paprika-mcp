"""Paprika sync adapter. No local Paprika database access is required."""

import gzip
import json
import os
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

ROOT = Path(__file__).resolve().parent
TOKEN_FILE = ROOT / ".local" / "token.json"
BASE = "https://www.paprikaapp.com/api"


class PaprikaError(Exception):
    """Safe, actionable error without response bodies or credentials."""


def uid(value: str) -> str:
    return str(UUID(value)).upper()


class RecipeFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str | None = None
    ingredients: str | None = None
    directions: str | None = None
    description: str | None = None
    notes: str | None = None
    nutritional_info: str | None = None
    servings: str | None = None
    difficulty: str | None = None
    prep_time: str | None = None
    cook_time: str | None = None
    total_time: str | None = None
    source: str | None = None
    source_url: str | None = None
    categories: list[str] | None = None
    rating: int | None = Field(default=None, ge=0, le=5)
    on_favorites: bool | None = None

    @field_validator("name")
    @classmethod
    def nonempty_name(cls, value):
        if value is not None and not value.strip():
            raise ValueError("name must not be blank")
        return value


class PantryFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ingredient: str | None = None
    quantity: str | None = None
    notes: str | None = None
    aisle: str | None = None
    location_uid: str | None = None
    purchase_date: str | None = None
    expiration_date: str | None = None
    in_stock: bool | None = None

    @field_validator("ingredient")
    @classmethod
    def nonempty_ingredient(cls, value):
        if value is not None and not value.strip():
            raise ValueError("ingredient must not be blank")
        return value

    @field_validator("location_uid")
    @classmethod
    def location(cls, value):
        return uid(value) if value else None

    @field_validator("purchase_date", "expiration_date")
    @classmethod
    def date(cls, value):
        if not value:
            return None
        for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(value, fmt).strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                pass
        raise ValueError("Use YYYY-MM-DD or YYYY-MM-DD HH:MM:SS")


def read_token() -> str:
    token = os.environ.get("PAPRIKA_TOKEN")
    if token:
        return token
    try:
        token = json.loads(TOKEN_FILE.read_text())["token"]
        if not isinstance(token, str) or not token:
            raise ValueError
        return token
    except (OSError, ValueError, KeyError, TypeError):
        raise PaprikaError("Sign in locally first: run .venv/bin/python login.py in paprika-mcp.") from None


def save_token(token: str) -> None:
    TOKEN_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    TOKEN_FILE.parent.chmod(0o700)
    temporary = TOKEN_FILE.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(json.dumps({"token": token}))
    temporary.chmod(0o600)
    temporary.replace(TOKEN_FILE)


class Paprika:
    def __init__(self, token: str | None = None, transport=None):
        self.token = token
        self.http = httpx.Client(timeout=30, follow_redirects=False, transport=transport)
        self.cache: dict[str, tuple[str, dict]] = {}

    def close(self):
        self.http.close()

    def request(self, method: str, path: str, *, authenticated=True, **kwargs):
        headers = {"User-Agent": "LocalPaprikaMCP/0.1", "Accept": "application/json"}
        if authenticated:
            headers["Authorization"] = "Bearer " + (self.token or read_token())
        try:
            response = self.http.request(method, BASE + path, headers=headers, **kwargs)
        except httpx.HTTPError:
            suffix = " The write outcome is unknown; read the record before retrying." if method == "POST" and authenticated else ""
            raise PaprikaError("Paprika network request failed." + suffix) from None
        if response.status_code in (401, 403):
            raise PaprikaError("Paprika rejected authentication. Run login.py locally to sign in again.")
        if not response.is_success:
            suffix = " Read the record before retrying a write." if method == "POST" and authenticated else ""
            raise PaprikaError(f"Paprika returned HTTP {response.status_code}." + suffix)
        try:
            body = response.json()
        except ValueError:
            raise PaprikaError("Paprika returned invalid JSON; check the record before retrying writes.") from None
        if not isinstance(body, dict) or "result" not in body or body.get("error"):
            raise PaprikaError("Paprika rejected the request or returned an unexpected response.")
        return body["result"]

    def login(self, email: str, password: str) -> str:
        result = self.request("POST", "/v1/account/login/", authenticated=False,
                              files={"email": (None, email), "password": (None, password)})
        if not isinstance(result, dict) or not isinstance(result.get("token"), str) or not result["token"]:
            raise PaprikaError("Login did not return a token.")
        return result["token"]

    def get(self, resource: str, version=2):
        return self.request("GET", f"/v{version}/sync/{resource}/")

    def post(self, resource: str, payload: Any, version=2):
        result = self.request("POST", f"/v{version}/sync/{resource}/",
                              files={"data": ("file", gzip.compress(json.dumps(payload).encode()), "application/octet-stream")})
        if result is not True:
            raise PaprikaError("Paprika did not confirm the write. Read the record before retrying.")

    def get_recipe(self, recipe_uid: str):
        record = self.get(f"recipe/{uid(recipe_uid)}")
        if not isinstance(record, dict) or record.get("uid", "").upper() != uid(recipe_uid):
            raise PaprikaError("Unexpected recipe response.")
        return record

    def search_recipes(self, query="", limit=20, offset=0):
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("limit must be 1–100 and offset must be nonnegative")
        index = self.get("recipes")
        if not isinstance(index, list):
            raise PaprikaError("Unexpected recipe index response.")
        alive = {item["uid"] for item in index}
        self.cache = {key: value for key, value in self.cache.items() if key in alive}
        for item in index:
            key, revision = item["uid"], item.get("hash")
            if not revision or key not in self.cache or self.cache[key][0] != revision:
                self.cache[key] = (revision, self.get_recipe(key))
        terms = query.casefold().split()
        matches = []
        for _, record in self.cache.values():
            text = " ".join(str(record.get(field) or "") for field in
                            ("name", "ingredients", "description", "notes", "categories")).casefold()
            if not record.get("in_trash") and all(term in text for term in terms):
                matches.append({key: record.get(key) for key in
                                ("uid", "hash", "name", "servings", "total_time", "categories", "rating")})
        matches.sort(key=lambda item: (item.get("name") or "").casefold())
        return {"total": len(matches), "offset": offset, "recipes": matches[offset:offset+limit]}

    def create_recipe(self, fields: RecipeFields):
        supplied = fields.model_dump(exclude_unset=True, exclude_none=True)
        if not all(supplied.get(field, "").strip() for field in ("name", "ingredients", "directions")):
            raise ValueError("New recipes require name, ingredients, and directions")
        record = {key: "" for key in ("name", "ingredients", "directions", "description", "notes",
                  "nutritional_info", "servings", "difficulty", "prep_time", "cook_time", "total_time",
                  "source", "source_url", "image_url", "photo", "photo_hash")}
        record.update(uid=str(uuid4()).upper(), hash=secrets.token_hex(32).upper(),
                      created=datetime.now().strftime("%Y-%m-%d %H:%M:%S"), categories=[], rating=0,
                      on_favorites=False, in_trash=False, is_pinned=False, photo_large=None,
                      photo_url=None, scale=None, on_grocery_list=None, cookbook_uid=None)
        record.update(supplied)
        self.post(f"recipe/{record['uid']}", record)
        return {"saved": True, "uid": record["uid"], "name": record["name"]}

    def update_recipe(self, recipe_uid: str, changes: RecipeFields, expected_hash: str):
        patch = changes.model_dump(exclude_unset=True, exclude_none=True)
        if not patch:
            raise ValueError("Provide at least one field to change")
        record = self.get_recipe(recipe_uid)
        if not expected_hash or record.get("hash") != expected_hash:
            raise PaprikaError("Recipe changed since it was read. Fetch it again before updating.")
        record.update(patch)
        record["hash"] = secrets.token_hex(32).upper()
        self.post(f"recipe/{uid(recipe_uid)}", record)
        self.cache.pop(record["uid"], None)
        return {"saved": True, "uid": record["uid"], "hash": record["hash"]}

    def pantry(self, query="", include_out_of_stock=True):
        records = self.get("pantry", version=3)
        if not isinstance(records, list):
            raise PaprikaError("Unexpected pantry response.")
        return [item for item in records if not item.get("deleted")
                and query.casefold() in str(item.get("ingredient", "")).casefold()
                and (include_out_of_stock or item.get("in_stock"))]

    @staticmethod
    def pantry_patch(fields: PantryFields):
        patch = fields.model_dump(exclude_unset=True)
        for field in ("ingredient", "in_stock"):
            if field in patch and patch[field] is None:
                raise ValueError(f"{field} cannot be null")
        if "expiration_date" in patch:
            patch["has_expiration"] = bool(patch["expiration_date"])
        return patch

    def add_pantry(self, fields: PantryFields):
        patch = self.pantry_patch(fields)
        if not patch.get("ingredient"):
            raise ValueError("ingredient is required")
        record = dict(uid=str(uuid4()).upper(), ingredient="", quantity="", notes="", aisle="",
                      aisle_uid=None, location_uid=None, purchase_date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      expiration_date=None, has_expiration=False, in_stock=True)
        record.update(patch)
        self.post("pantry", [record], version=3)
        return {"saved": True, "item": record}

    def update_pantry(self, item_uid: str, changes: PantryFields):
        patch = self.pantry_patch(changes)
        if not patch:
            raise ValueError("Provide at least one field to change")
        record = next((item for item in self.pantry() if item["uid"].upper() == uid(item_uid)), None)
        if record is None:
            raise PaprikaError("Pantry item not found. List pantry items to obtain its UID.")
        record.update(patch)
        self.post("pantry", [record], version=3)
        return {"saved": True, "item": record}
