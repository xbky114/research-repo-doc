#!/usr/bin/env python3
"""Track document layouts and reviewed Git revisions outside research repositories."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


ROLES = ("doc1", "doc2", "doc3", "doc4")
DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "state" / "repositories.json"


def repository_root(value):
    root = Path(value).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Repository directory does not exist: {root}")
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True, check=False,
        )
    except FileNotFoundError:
        return root
    if result.returncode == 0:
        # Git for Windows emits UTF-8 paths regardless of the active code page.
        return Path(result.stdout.decode("utf-8").rstrip("\r\n")).resolve()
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
        paths = record.get("reviewed_worktree_paths", [])
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            raise ValueError(f"Invalid worktree paths in {root}")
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
    if len({Path(value) for value in documents.values()}) != len(ROLES):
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
        # Only the changes command needs to return a potentially long path list.
        result["record"] = {k: v for k, v in record.items() if k != "reviewed_worktree_paths"}
        result["layout"] = {
            "docs_dir": path_status(root, record["docs_dir"]),
            "documents": {
                role: path_status(root, record["documents"][role]) for role in ROLES
            },
        }
    return result


def retry_windows_io(operation, *args, timeout):
    """Wait briefly for a competing lock or an open reader to go away."""
    if os.name != "nt":
        return operation(*args)
    deadline = time.monotonic() + timeout
    while True:
        try:
            return operation(*args)
        except OSError as error:
            # CRT lock conflicts report EACCES, or zero on some Wine versions.
            if error.errno not in (errno.EACCES, 0) or time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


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
        # Windows can deny replacement while a concurrent query reads the file.
        retry_windows_io(os.replace, temporary_path, path, timeout=1)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def git(root, *args):
    """Read Git metadata without external diff drivers or index refresh writes."""
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(root), *args],
        capture_output=True, check=True,
    ).stdout


def head_commit(root):
    try:
        return git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def changed_paths(root, *revisions):
    # List both sides of renames. Never request patches or file contents.
    data = git(root, "diff", "--name-only", "--no-renames", "-z",
               "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
               *revisions, "--")
    return set(data.decode().split("\0")) - {""}


def worktree_paths(root):
    untracked = git(root, "ls-files", "--others", "--exclude-standard",
                    "--directory", "--no-empty-directory", "-z")
    return (changed_paths(root, "--cached") | changed_paths(root)
            | set(untracked.decode().split("\0"))) - {""}


def documents_present(root, record):
    return record is not None and all(
        absolute_path(root, path).is_file() for path in record["documents"].values()
    )


def changes(root, record):
    head = head_commit(root)
    base = (record or {}).get("last_documented_commit")
    full = {"mode": "full", "head": head, "base": base}
    if not head:
        return {**full, "reason": "no_git_head"}
    if (not isinstance(base, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", base)
            or "reviewed_worktree_paths" not in record):
        return {**full, "reason": "no_reliable_baseline"}
    if not documents_present(root, record):
        return {**full, "reason": "missing_document"}
    try:
        git(root, "merge-base", "--is-ancestor", base, head)
        paths = changed_paths(root, base, head) | worktree_paths(root)
        # Include files reviewed while dirty, even if later restored or removed.
        paths.update(record["reviewed_worktree_paths"])
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        return {**full, "reason": "unreliable_history_or_diff"}
    return {"mode": "incremental", "head": head, "base": base, "paths": sorted(paths)}


def mark_documented(root, record, args):
    if not documents_present(root, record):
        raise ValueError("All four registered documents must exist before marking a review")
    if args.head != head_commit(root):
        raise ValueError("HEAD changed or missing; review changes again before marking")
    dirty = sorted(worktree_paths(root))
    if args.head != head_commit(root):
        raise ValueError("HEAD changed during review; baseline not updated")
    result = {
        **record,
        "last_documented_commit": args.head,
        "last_documented_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        "reviewed_worktree_paths": dirty,
    }
    if args.languages:
        result["document_languages"] = dict(zip(ROLES, args.languages))
    return result


@contextmanager
def registry_lock(registry):
    """Lock a stable sidecar across the entire read-modify-replace operation."""
    lock_path = registry.with_name(registry.name + ".lock")
    with lock_path.open("ab") as lock:
        if os.name == "nt":
            import msvcrt

            # Always lock byte zero, even when the lock file is empty.
            lock.seek(0)
            retry_windows_io(msvcrt.locking, lock.fileno(), msvcrt.LK_NBLCK, 1, timeout=10)
            try:
                yield
            finally:
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield


def update_registry(root, registry, args):
    registry.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with registry_lock(registry):
        data = read_registry(registry)
        old = data["repositories"].get(str(root))
        if args.command == "mark-documented":
            record = mark_documented(root, old, args)
        else:
            layout = make_layout(root, args)
            if old is not None:
                old_layout = {key: old[key] for key in ("docs_dir", "documents")}
                if old_layout == layout:
                    return {**describe(root, registry, old), "changed": False}
                if not args.replace:
                    raise ValueError("Layout already registered; inspect it before using --replace")
            # A new layout needs a fresh review, even at the same commit.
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
    for command in ("get", "register", "changes", "mark-documented"):
        subparser = commands.add_parser(command)
        subparser.add_argument("--repo", default=".", help="Project directory; resolves to Git root when available")
        if command == "register":
            subparser.add_argument("--docs-dir", default="docs")
            for role in ROLES:
                subparser.add_argument(f"--{role}")
            subparser.add_argument("--replace", action="store_true", help="Replace a deliberately changed layout")
        elif command == "mark-documented":
            subparser.add_argument("--head", required=True, help="Commit returned by changes before review")
            subparser.add_argument("--languages", nargs=4, metavar="LANG", help="Language of doc1 through doc4")
    commands.add_parser("list")
    args = parser.parse_args()
    registry = Path(args.registry).expanduser().resolve()
    try:
        if args.command == "list":
            result = {"registry": str(registry), **read_registry(registry)}
        else:
            root = repository_root(args.repo)
            if args.command in ("register", "mark-documented"):
                result = update_registry(root, registry, args)
            else:
                record = read_registry(registry)["repositories"].get(str(root))
                result = changes(root, record) if args.command == "changes" else describe(root, registry, record)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"repo_state: {error}", file=sys.stderr)
        return 1
    # Redirected Windows streams can use a code page that cannot encode the paths.
    print(json.dumps(result, ensure_ascii=sys.stdout.encoding != "utf-8", indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
