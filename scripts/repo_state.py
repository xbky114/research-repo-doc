#!/usr/bin/env python3
"""Persist research-repo-doc layouts; never create project documents."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROLES = ("doc1", "doc2", "doc3", "doc4")
DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "state" / "repositories.json"


def repository_root(value):
    root = Path(value).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Repository directory does not exist: {root}")
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=False,
        )
    except FileNotFoundError:
        return root
    if result.returncode == 0:
        return Path(result.stdout.strip()).resolve()
    return root


def read_registry(path):
    if not path.exists():
        return {"version": 1, "repositories": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Unsupported registry format; existing file was not changed")
    records = data.get("repositories")
    if not isinstance(records, dict):
        raise ValueError("Invalid registry repositories; existing file was not changed")
    for root, record in records.items():
        if not Path(root).is_absolute() or not isinstance(record, dict):
            raise ValueError("Invalid repository record")
        for key in ("initialized_at", "updated_at", "docs_dir"):
            if not isinstance(record.get(key), str) or not record[key]:
                raise ValueError(f"Missing or invalid {key} in {root}")
        documents = record.get("documents")
        if not isinstance(documents, dict) or set(documents) != set(ROLES):
            raise ValueError(f"Expected four document roles in {root}")
        if any(not isinstance(value, str) or not value for value in documents.values()):
            raise ValueError(f"Invalid document paths in {root}")
    return data


def absolute_path(root, value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def stored_path(root, path):
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def make_layout(root, args):
    docs_dir = absolute_path(root, args.docs_dir)
    if docs_dir.exists() and not docs_dir.is_dir():
        raise ValueError(f"Documentation directory is not a directory: {docs_dir}")
    defaults = {
        "doc1": root / "README.md",
        "doc2": docs_dir / "DATA_FLOW.md",
        "doc3": docs_dir / "CODE_STRUCTURE.md",
        "doc4": docs_dir / "USER.md",
    }
    documents = {}
    for role in ROLES:
        path = absolute_path(root, getattr(args, role) or defaults[role])
        if path.exists() and not path.is_file():
            raise ValueError(f"Document path is not a file: {path}")
        documents[role] = stored_path(root, path)
    if len(set(documents.values())) != len(ROLES):
        raise ValueError("Each document role must have a distinct path")
    return {"docs_dir": stored_path(root, docs_dir), "documents": documents}


def path_status(root, value):
    path = absolute_path(root, value)
    if path.is_file():
        kind = "file"
    elif path.is_dir():
        kind = "directory"
    elif path.exists():
        kind = "other"
    else:
        kind = "missing"
    return {"path": str(path), "exists": path.exists(), "kind": kind}


def describe(root, registry, record):
    result = {
        "repository": str(root), "registry": str(registry),
        "registered": record is not None,
    }
    if record is not None:
        result["record"] = record
        result["layout"] = {
            "docs_dir": path_status(root, record["docs_dir"]),
            "documents": {
                role: path_status(root, record["documents"][role]) for role in ROLES
            },
        }
    return result


def write_registry(path, data):
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def register(root, registry, args):
    layout = make_layout(root, args)
    registry.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = registry.with_name(registry.name + ".lock")
    with lock_path.open("a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        data = read_registry(registry)
        old = data["repositories"].get(str(root))
        if old is not None:
            old_layout = {key: old[key] for key in ("docs_dir", "documents")}
            if old_layout == layout:
                return {**describe(root, registry, old), "changed": False}
            if not args.replace:
                raise ValueError("Layout already registered; inspect it before using --replace")
        now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        record = {
            "initialized_at": old["initialized_at"] if old else now,
            "updated_at": now,
            **layout,
        }
        data["repositories"][str(root)] = record
        write_registry(registry, data)
        return {**describe(root, registry, record), "changed": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="Registry override for testing")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("get", "register"):
        subparser = commands.add_parser(command)
        subparser.add_argument("--repo", default=".", help="Project directory; resolves to Git root when available")
        if command == "register":
            subparser.add_argument("--docs-dir", default="docs")
            for role in ROLES:
                subparser.add_argument(f"--{role}")
            subparser.add_argument("--replace", action="store_true", help="Replace a deliberately changed layout")
    commands.add_parser("list")
    args = parser.parse_args()
    registry = Path(args.registry).expanduser().resolve()
    try:
        if args.command == "list":
            result = {"registry": str(registry), **read_registry(registry)}
        else:
            root = repository_root(args.repo)
            if args.command == "register":
                result = register(root, registry, args)
            else:
                result = describe(root, registry, read_registry(registry)["repositories"].get(str(root)))
    except (OSError, ValueError) as error:
        print(f"repo_state: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
