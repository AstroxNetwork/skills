"""Ordinary assets, task tags and folders. CLI and MCP use the same requests."""
from __future__ import annotations

import re

from . import presentation, transport
from .results import CommandUsageError

KINDS = {"asset": 0, "task": 1}
MEDIA = {"IMAGE": 0, "VIDEO": 1, "AUDIO": 2}
FOLDERS = "/api/user-folders"
NUMBER = {"type": "string", "pattern": "^[1-9][0-9]{0,18}$"}
KIND = {"enum": list(KINDS)}
NAME = {"type": "string", "minLength": 1}
ITEM = {"kind": KIND, "itemId": {"type": "string", "pattern": "^[A-Za-z0-9]{1,64}$"}}
FILTERS = {"folderId": NUMBER, "tagId": NUMBER, "untagged": {"type": "boolean"}}


def tools(tool):
    folder = {"folderId": NUMBER}
    return [
        tool("asset_list", "List ordinary assets. Defaults to root without filters, all folders with filters. Status 1 means finished (including failed), 0 processing.", {
            "page": {"type": "integer", "minimum": 1},
            "pageSize": {"type": "integer", "minimum": 1, "maximum": 100},
            "name": NAME, "status": {"enum": ["0", "1"]}, "assetType": {"enum": list(MEDIA)},
            "tags": {"type": "array", "items": NAME}, **folder,
            "root": {"type": "boolean"}, "all": {"type": "boolean"}}),
        tool("tag_list", "List available asset or task tags and IDs.", {"kind": KIND}, ("kind",)),
        tool("folder_list", "List folders by kind.", {"kind": KIND}, ("kind",)),
        tool("folder_get", "Get a folder by ID.", folder, ("folderId",)),
        tool("folder_create", "Create a folder.", {"kind": KIND, "name": NAME}, ("kind", "name"), read_only=False),
        tool("folder_rename", "Rename a folder.", {**folder, "name": NAME}, ("folderId", "name"), read_only=False),
        tool("folder_delete", "Delete a folder after explicit confirmation. Contents are retained.",
             {**folder, "confirmed": {"type": "boolean"}}, ("folderId", "confirmed"), read_only=False, destructive=True),
        tool("folder_sort", "Order folders by ID, first to last.",
             {"ids": {"type": "array", "minItems": 1, "maxItems": 100, "items": NUMBER}}, ("ids",), read_only=False),
        tool("folder_current", "Get an item's current folder.", ITEM, tuple(ITEM)),
        tool("folder_move", "Move an item to a folder of the same kind.", {**ITEM, **folder}, (*ITEM, "folderId"), read_only=False),
        tool("folder_clear", "Remove an item from its folder, keeping the item.", ITEM, tuple(ITEM), read_only=False),
    ]


def number(value):
    if not isinstance(value, str) or not re.fullmatch(NUMBER["pattern"], value) or int(value) > 2**63 - 1:
        raise CommandUsageError("Expected a positive decimal folder or tag ID")
    return int(value)


def nonempty(value):
    if not isinstance(value, str) or not value.strip():
        raise CommandUsageError("Names and tags cannot be blank")
    return value.strip()


def record(row):
    result = presentation.public_fields(row, ("id", "name", "folder_type", "sortOrder", "create_time", "update_time"))
    if "id" in result:
        result["id"] = str(number(str(result["id"])))
    return result


def asset(row):
    result = presentation.public_asset(row)
    if isinstance(row.get("tags"), list):
        result["tags"] = [tag for tag in row["tags"] if isinstance(tag, str)]
    return result


def asset_query(args):
    page, size = args.get("page", 1), args.get("pageSize", 20)
    if page < 1 or not 1 <= size <= 100:
        raise CommandUsageError("Invalid page or page size (1-100)")
    query = [("page", str(page)), ("pageSize", str(size))]
    for key in ("name", "status"):
        if key in args:
            query.append((key, nonempty(args[key])))
    if "assetType" in args:
        query.append(("asset_type", str(MEDIA[args["assetType"]])))
    query.extend(("tags", nonempty(tag)) for tag in args.get("tags", []))
    if sum(bool(args.get(k)) for k in ("root", "all", "folderId")) > 1:
        raise CommandUsageError("Choose only one of root, all or folderId")
    if "folderId" in args:
        query.append(("folder_id", str(number(args["folderId"]))))
    elif args.get("root") or (len(query) == 2 and not args.get("all")):
        query.append(("folder_scope", "root"))
    return query


def request(action, args):
    if action == "asset_list":
        return "GET", "/api/user-assets", {"query": asset_query(args)}
    if action in ("folder_list", "tag_list"):
        key, path = ("folder_type", FOLDERS) if action == "folder_list" else ("tag_type", "/api/user-tags")
        return "GET", path, {"query": [(key, str(KINDS[args["kind"]]))]}
    if action == "folder_sort":
        ids = [number(i) for i in args["ids"]]
        if not 1 <= len(ids) <= 100 or len(set(ids)) != len(ids):
            raise CommandUsageError("Supply 1-100 different folder IDs")
        return "PUT", FOLDERS + "/sort-order", {"payload": [
            {"id": i, "sort_order": len(ids) - offset} for offset, i in enumerate(ids)]}
    if action in ("folder_current", "folder_move", "folder_clear"):
        prefix = "/api/user-assets" if args["kind"] == "asset" else "/api/tasks"
        path = prefix + "/" + presentation.public_id(args["itemId"], "itemId") + "/folder"
        if action == "folder_move":
            return "PUT", path, {"payload": {"folder_id": number(args["folderId"])}}
        return ("GET" if action == "folder_current" else "DELETE"), path, {}
    if action in ("folder_create", "folder_rename"):
        name = nonempty(args["name"])
        if len(name.encode("utf-16-le")) > 256:
            raise CommandUsageError("Folder name must be at most 128 characters")
        if action == "folder_create":
            return "POST", FOLDERS, {"payload": {"name": name, "folder_type": KINDS[args["kind"]]}}
        return "PUT", f'{FOLDERS}/{number(args["folderId"])}', {"payload": {"name": name}}
    path = f'{FOLDERS}/{number(args["folderId"])}'
    if action == "folder_get":
        return "GET", path, {}
    if action != "folder_delete" or args.get("confirmed") is not True:
        raise CommandUsageError("Deleting a folder requires explicit confirmation (--confirm). Contents are kept.")
    return "DELETE", path, {}


def execute(action, args):
    method, path, options = request(action, args)
    data = transport.response_data(*transport.send(method, path, **options))
    if action == "asset_list":
        return presentation.public_page(data, asset)
    if action in ("folder_list", "tag_list"):
        if not isinstance(data, list):
            raise ValueError("Expected a list of folders or tags")
        return [record(row) for row in data]
    if action in ("folder_sort", "folder_clear", "folder_delete"):
        return {"ok": True}
    if action == "folder_current" and (data is None or isinstance(data, dict) and "id" not in data):
        return {"folder": None}
    return record(data)


def cli_args(args):
    return {k: v for k, v in vars(args).items() if k in args.fields and v is not None}


def command(args):
    presentation.print_result(execute(args.action, cli_args(args)), view="materials" if args.action == "asset_list" else None)
    return 0


def add_parsers(sub, assets):
    folders = sub.add_parser("folders", help="Organize ordinary assets and tasks").add_subparsers(required=True)
    tags = sub.add_parser("tags", help="Look up tags for filtering").add_subparsers(required=True)
    for spec in tools(lambda name, desc, fields, *a, **kw: (name, desc, fields)):
        action, desc, fields = spec
        group, verb = action.split("_")
        parser = {"asset": assets, "tag": tags, "folder": folders}[group].add_parser(verb, help=desc, description=desc)
        parser.set_defaults(func=command, action=action, fields=tuple(fields))
        if group == "asset":
            parser.add_argument("--page", type=int, default=1)
            parser.add_argument("--page-size", dest="pageSize", type=int, default=20)
            parser.add_argument("--name")
            parser.add_argument("--status", choices=["0", "1"])
            parser.add_argument("--type", dest="assetType", choices=list(MEDIA))
            parser.add_argument("--tag", dest="tags", action="append")
            scope = parser.add_mutually_exclusive_group()
            scope.add_argument("--root", action="store_true")
            scope.add_argument("--all", action="store_true")
            scope.add_argument("--folder-id", dest="folderId")
            continue
        if "kind" in fields:
            parser.add_argument("--kind", required=True, choices=list(KINDS))
        if "itemId" in fields:
            parser.add_argument("--item", dest="itemId", required=True)
        if "folderId" in fields:
            if verb == "move":
                parser.add_argument("--folder-id", dest="folderId", required=True)
            else:
                parser.add_argument("folderId")
        if "name" in fields:
            parser.add_argument("--name", required=True)
        if verb == "sort":
            parser.add_argument("--ids", nargs="+", required=True)
        if verb == "delete":
            parser.add_argument("--confirm", dest="confirmed", action="store_true", required=True)
