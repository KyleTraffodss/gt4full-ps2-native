"""Bounded, local-only folder-v1 and flat PSU save manager; no game payload interpreter."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import uuid

import psu_format as psu

MANIFEST = "save-manifest.json"
FORMAT = "folder-v1"
MAX_TOTAL = 8 * 1024 * 1024
MAX_MANIFEST = 256 * 1024
MAX_ENTRIES = 1024
REGEX_ID = re.compile(r"[A-Z]{4}-[0-9]{5}\Z")
REGEX_SLOT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}\Z")
REGEX_GEN = re.compile(r"[0-9a-f]{32}\Z")
REGEX_SHA = re.compile(r"[0-9a-f]{64}\Z")
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class SaveError(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


def require(condition, code, detail):
    if not condition:
        raise SaveError(code, detail)


def check_item(path: Path, directory=False):
    try:
        st = path.lstat()
    except FileNotFoundError:
        raise SaveError("MISSING_INPUT", f"Missing required {'directory' if directory else 'file'}")
    require(not stat.S_ISLNK(st.st_mode) and not getattr(st, "st_file_attributes", 0) & REPARSE,
            "UNSAFE_PATH", "Links and reparse points are not supported")
    require((stat.S_ISDIR if directory else stat.S_ISREG)(st.st_mode), "UNSAFE_PATH", "Unexpected filesystem object type")
    if not directory:
        require(st.st_nlink == 1, "UNSAFE_PATH", "Hardlinked files are not supported")
    return st


def clean_parent_chain(path: Path):
    # Walk actual lexical parents; do not resolve a symlink before checking it.
    absolute = Path(os.path.abspath(path))
    for parent in reversed(absolute.parents):
        check_item(parent, True)
    return absolute


def clean_directory(path: Path):
    absolute = clean_parent_chain(path)
    check_item(absolute, True)
    return absolute


def fingerprint(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, getattr(st, "st_birthtime_ns", st.st_ctime_ns) if os.name == "nt" else st.st_ctime_ns)


def read_bounded(path: Path, maximum: int):
    before = check_item(path)
    require(before.st_size <= maximum, "OVERSIZE", "File exceeds configured limit")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as f:
            require(fingerprint(os.fstat(f.fileno())) == fingerprint(before), "SOURCE_CHANGED", "File changed before read")
            data = f.read(maximum + 1)
            require(len(data) <= maximum, "OVERSIZE", "File exceeds configured limit")
            require(fingerprint(os.fstat(f.fileno())) == fingerprint(before), "SOURCE_CHANGED", "File changed while reading")
        require(fingerprint(check_item(path)) == fingerprint(before) and len(data) == before.st_size,
                "SOURCE_CHANGED", "File changed after read")
        return data
    except OSError as exc:
        raise SaveError("IO_ERROR", f"Read failed: errno={exc.errno}") from exc


def duplicates(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "CORRUPT", "Duplicate JSON key")
        result[key] = value
    return result


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def parse_json(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=duplicates,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite constant")))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise SaveError("CORRUPT", "Invalid JSON") from exc


def sha(data: bytes):
    return hashlib.sha256(data).hexdigest()


def name_key(name):
    require(isinstance(name, str) and 1 <= len(name) <= 32 and name.isascii(), "UNSAFE_NAME", "Invalid name length or encoding")
    require(all(32 <= ord(c) < 127 and c not in '/\\:<>\"|?*' for c in name)
            and name not in (".", "..") and not name.endswith((".", " "))
            and name.split(".", 1)[0].upper() not in RESERVED and name.casefold() != MANIFEST.casefold(),
            "UNSAFE_NAME", "Unsafe save filename")
    return name.casefold()


@dataclass(frozen=True)
class Folder:
    manifest: dict
    payload: dict[str, bytes]
    source_hash: str
    source_format: str = FORMAT
    identity_basis: str = "declared_folder_manifest_only"

    @property
    def digest(self):
        return sha(json_bytes(self.manifest))


def detect(source: Path):
    path = clean_parent_chain(source)
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise SaveError("MISSING_INPUT", "Source not found") from exc
    require(not stat.S_ISLNK(st.st_mode) and not getattr(st, "st_file_attributes", 0) & REPARSE,
            "UNSAFE_PATH", "Links and reparse points rejected")
    if not stat.S_ISDIR(st.st_mode):
        check_item(path)
        if st.st_size < psu.RECORD:
            raise SaveError("UNSUPPORTED", "No supported structural PSU header")
        raw = read_bounded(path, psu.MAX_CONTAINER)
        require(psu.candidate(raw), "UNSUPPORTED", "No supported PSU structure; raw/MAX/PSV/CBS/save-state unsupported")
        return psu.FORMAT
    if not (path / MANIFEST).exists():
        raise SaveError("UNSUPPORTED", "No folder-v1 manifest; bare exported save folders are not implemented")
    return FORMAT


def inspect_folder(source: Path, expected_id: str | None = None):
    source = Path(source)
    require(detect(source) == FORMAT, "UNSUPPORTED", "Expected folder-v1 source")
    source = clean_directory(source)
    if expected_id is not None:
        require(isinstance(expected_id, str) and REGEX_ID.fullmatch(expected_id), "INVALID_ID", "Expected game ID must match AAAA-00000")
    raw = read_bounded(source / MANIFEST, MAX_MANIFEST)
    manifest = parse_json(raw)
    require(isinstance(manifest, dict), "CORRUPT", "Manifest must be an object")
    require(manifest.get("format") == FORMAT, "UNSUPPORTED", "Unknown manifest format")
    require(set(manifest) == {"format", "game_id", "entries"}, "CORRUPT", "Unexpected manifest keys")
    game_id = manifest["game_id"]
    require(isinstance(game_id, str) and REGEX_ID.fullmatch(game_id), "REGION_UNKNOWN", "Missing or invalid declared game ID")
    if expected_id is not None:
        require(game_id == expected_id, "REGION_MISMATCH", "Declared ID differs from expected ID")
    entries = manifest["entries"]
    require(isinstance(entries, list), "CORRUPT", "Entries must be a list")
    require(len(entries) <= MAX_ENTRIES, "OVERSIZE", "Too many entries")
    names = set()
    files = {}
    total = 0
    for entry in entries:
        require(isinstance(entry, dict) and set(entry) == {"name", "size", "sha256"}, "CORRUPT", "Invalid entry shape")
        name, size, digest = entry["name"], entry["size"], entry["sha256"]
        key = name_key(name)
        require(key not in names, "DUPLICATE_NAME", "Duplicate/case-colliding file")
        names.add(key)
        require(type(size) is int and size >= 0 and isinstance(digest, str) and REGEX_SHA.fullmatch(digest),
                "CORRUPT", "Invalid size or hash")
        total += size
        require(total <= MAX_TOTAL, "OVERSIZE", "Payload exceeds configured limit")
        data = read_bounded(source / name, size)
        require(len(data) == size and sha(data) == digest, "HASH_MISMATCH", "Entry hash or size differs from manifest")
        files[name] = data
    actual = set()
    for path in source.iterdir():
        actual.add(path.name)
        require(len(actual) <= MAX_ENTRIES + 1, "OVERSIZE", "Too many filesystem entries")
    require(actual == {MANIFEST, *files}, "CORRUPT", "Folder contains unlisted files or unexpected spelling")
    require(read_bounded(source / MANIFEST, MAX_MANIFEST) == raw, "SOURCE_CHANGED", "Manifest changed during read")
    for name, data in files.items():
        require(read_bounded(source / name, len(data)) == data, "SOURCE_CHANGED", "Payload changed during read")
    manifest = {"format": FORMAT, "game_id": game_id,
                "entries": sorted(entries, key=lambda e: e["name"])}
    return Folder(manifest, files, sha(raw))


def inspect_source(source: Path, expected_id: str | None = None):
    source = Path(source)
    if detect(source) == FORMAT:
        return inspect_folder(source, expected_id)
    raw = read_bounded(clean_parent_chain(source), psu.MAX_CONTAINER)
    try:
        obj = psu.parse(raw, expected_id)
    except psu.PsuError as exc:
        raise SaveError(exc.code, str(exc)) from exc
    entries = [{"name": name, "size": len(data), "sha256": sha(data)}
               for name, data in sorted(obj.payload.items())]
    manifest = {"format": FORMAT, "game_id": obj.game_id, "entries": entries}
    return Folder(manifest, obj.payload, sha(raw), psu.FORMAT, "psu_root_name_only")


def slot_name(slot):
    require(isinstance(slot, str) and REGEX_SLOT.fullmatch(slot) and slot.upper() not in RESERVED,
            "INVALID_SLOT", "Invalid slot ID")
    # Canonical case so Windows and POSIX have the same slot identity.
    return slot.lower()


def token(value):
    require(isinstance(value, str) and REGEX_GEN.fullmatch(value), "CORRUPT", "Invalid generation ID")
    return value


def sync_directory(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    # Windows Python cannot portably fsync directory handles. File fsync and
    # same-directory replace are still used; power-loss durability is unverified.


def write_new(path, data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def ensure_dir(path):
    try:
        path.mkdir()
    except FileExistsError:
        pass
    check_item(path, True)


@contextmanager
def lock_slot(path):
    # Lock a persistent file, never unlink it. Native locks release on process exit.
    try:
        if not path.exists():
            try:
                write_new(path, b"\0")
            except FileExistsError:
                pass
        check_item(path)
        with path.open("r+b") as handle:
            check_item(path)
            if os.name == "nt":
                import msvcrt
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    raise SaveError("SLOT_BUSY", "Slot currently locked") from exc
                try:
                    yield
                finally:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise SaveError("SLOT_BUSY", "Slot currently locked") from exc
                try:
                    yield
                finally:
                    fcntl.flock(handle, fcntl.LOCK_UN)
    except FileNotFoundError as exc:
        raise SaveError("IO_ERROR", "Lock path unavailable") from exc


class Store:
    def __init__(self, root: Path, fault=None):
        self.root = clean_parent_chain(Path(root))
        ensure_dir(self.root)
        self.root = clean_directory(self.root)
        self.fault = fault or (lambda phase: None)

    @contextmanager
    def _locked(self, slot):
        location = self.root / slot_name(slot)
        ensure_dir(location)
        with lock_slot(location / "slot.lock"):
            for name in ("generations", "backups"):
                ensure_dir(location / name)
            yield location

    def _pointer(self, slot):
        path = slot / "current.json"
        if not os.path.lexists(path):
            return None
        obj = parse_json(read_bounded(path, 4096))
        require(isinstance(obj, dict) and set(obj) == {"generation", "digest", "game_id"}, "CORRUPT", "Invalid pointer shape")
        token(obj["generation"])
        require(isinstance(obj["digest"], str) and REGEX_SHA.fullmatch(obj["digest"])
                and isinstance(obj["game_id"], str) and REGEX_ID.fullmatch(obj["game_id"]), "CORRUPT", "Invalid pointer metadata")
        return obj

    def _payload(self, slot, pointer):
        require(pointer is not None, "EMPTY_SLOT", "Slot has no current save")
        obj = inspect_folder(slot / "generations" / token(pointer["generation"]), pointer["game_id"])
        require(obj.digest == pointer["digest"], "HASH_MISMATCH", "Generation differs from recorded digest")
        return obj

    def _new_pointer(self, generation, folder):
        return {"generation": generation, "digest": folder.digest, "game_id": folder.manifest["game_id"]}

    def _create_folder(self, destination, folder):
        destination.mkdir()
        try:
            for name, data in folder.payload.items():
                self.fault("payload_write")
                write_new(destination / name, data)
            write_new(destination / MANIFEST, json_bytes(folder.manifest))
            sync_directory(destination)
            self.fault("before_recheck")
            reread = inspect_folder(destination, folder.manifest["game_id"])
            require(reread.digest == folder.digest and reread.payload == folder.payload, "HASH_MISMATCH", "Staged payload differs")
        except BaseException:
            shutil.rmtree(destination)
            raise

    def _atomic_pointer(self, slot, new, prior):
        path = slot / "current.json"
        temp = slot / (".pointer-" + uuid.uuid4().hex)
        try:
            self.fault("pointer_write")
            write_new(temp, json_bytes(new))
            self.fault("before_publish")
            os.replace(temp, path)
            try:
                sync_directory(slot)
                self.fault("after_publish")
                require(self._pointer(slot) == new, "HASH_MISMATCH", "Published pointer differs")
                self._payload(slot, new)
            except (OSError, SaveError):
                # Restore known-good old pointer without the injected fault path.
                # If real media I/O prevents rollback, preserve both generations
                # and signal recovery-required; never pretend old pointer won.
                try:
                    if prior is None:
                        path.unlink()
                    else:
                        restore = slot / (".rollback-" + uuid.uuid4().hex)
                        write_new(restore, json_bytes(prior))
                        os.replace(restore, path)
                    sync_directory(slot)
                    require(self._pointer(slot) == prior, "RECOVERY_REQUIRED", "Rollback verification failed")
                except (OSError, SaveError) as exc:
                    raise SaveError("RECOVERY_REQUIRED", "Pointer rollback failed; generations preserved") from exc
                raise
        finally:
            if temp.exists():
                temp.unlink()

    def _backup(self, slot, prior):
        self._payload(slot, prior)
        backup_id = uuid.uuid4().hex
        self.fault("backup_write")
        write_new(slot / "backups" / (backup_id + ".json"), json_bytes(prior))
        sync_directory(slot / "backups")
        return backup_id

    def _read_backup(self, slot, backup_id):
        value = parse_json(read_bounded(slot / "backups" / (token(backup_id) + ".json"), 4096))
        require(isinstance(value, dict) and set(value) == {"generation", "digest", "game_id"}, "CORRUPT", "Invalid backup descriptor")
        require(isinstance(value["digest"], str) and REGEX_SHA.fullmatch(value["digest"])
                and isinstance(value["game_id"], str) and REGEX_ID.fullmatch(value["game_id"]), "CORRUPT", "Invalid backup metadata")
        self._payload(slot, value)
        return value

    def current(self, slot):
        with self._locked(slot) as location:
            current = self._pointer(location)
            if current is not None:
                self._payload(location, current)
            return current

    def import_folder(self, source, slot, expected_id):
        require(expected_id is not None, "REGION_UNKNOWN", "Expected game ID is required")
        folder = inspect_folder(Path(source), expected_id)
        return self._import(folder, slot, expected_id)

    def import_source(self, source, slot, expected_id):
        require(expected_id is not None, "REGION_UNKNOWN", "Expected game ID is required")
        folder = inspect_source(Path(source), expected_id)
        return self._import(folder, slot, expected_id)

    def _import(self, folder, slot, expected_id):
        with self._locked(slot) as location:
            prior = self._pointer(location)
            if prior is not None:
                self._payload(location, prior)
                require(prior["game_id"] == expected_id, "REGION_MISMATCH", "Slot belongs to different game ID")
            generation = uuid.uuid4().hex
            dest = location / "generations" / generation
            self._create_folder(dest, folder)
            # Generation is immutable; preserve it if any later phase fails.
            sync_directory(location / "generations")
            backup = self._backup(location, prior) if prior is not None else None
            new = self._new_pointer(generation, folder)
            self._atomic_pointer(location, new, prior)
            hash_key = "manifest_source_sha256" if folder.source_format == FORMAT else "source_container_sha256"
            return {"pointer": new, "backup": backup, hash_key: folder.source_hash,
                    "source_format": folder.source_format, "identity_basis": folder.identity_basis}

    def backup(self, slot):
        with self._locked(slot) as location:
            return self._backup(location, self._pointer(location))

    def restore(self, slot, backup_id):
        with self._locked(slot) as location:
            prior = self._pointer(location)
            if prior is not None:
                self._payload(location, prior)
            target = self._read_backup(location, backup_id)
            require(prior is None or prior["game_id"] == target["game_id"], "REGION_MISMATCH", "Backup differs from current slot region")
            backup = self._backup(location, prior) if prior is not None else None
            self._atomic_pointer(location, target, prior)
            return {"pointer": target, "backup": backup}

    def export(self, slot, destination):
        dest = clean_parent_chain(Path(destination))
        require(not os.path.lexists(dest), "DEST_EXISTS", "Export destination already exists")
        # Exclude store root/subtree and input generation files from export.
        require(not dest.is_relative_to(self.root), "UNSAFE_PATH", "Destination inside managed store")
        with self._locked(slot) as location:
            folder = self._payload(location, self._pointer(location))
            # mkdir exclusive; never replace a user directory. Until final manifest
            # and recheck, interrupted export is not accepted as a folder-v1 save.
            self._create_folder(dest, folder)
            sync_directory(dest.parent)
            return {"digest": folder.digest, "bytes": sum(map(len, folder.payload.values()))}

    def export_psu(self, slot, destination, root_name):
        dest = clean_parent_chain(Path(destination))
        require(not os.path.lexists(dest), "DEST_EXISTS", "Export destination already exists")
        require(not dest.is_relative_to(self.root), "UNSAFE_PATH", "Destination inside managed store")
        with self._locked(slot) as location:
            folder = self._payload(location, self._pointer(location))
            try:
                raw = psu.encode(root_name, folder.payload, folder.manifest["game_id"])
                parsed = psu.parse(raw, folder.manifest["game_id"])
            except psu.PsuError as exc:
                raise SaveError(exc.code, str(exc)) from exc
            require(parsed.payload == folder.payload, "HASH_MISMATCH", "PSU encode roundtrip differs")
            created = False
            try:
                with dest.open("xb") as out:
                    created = True
                    self.fault("payload_write")
                    out.write(raw)
                    out.flush()
                    os.fsync(out.fileno())
                reread = inspect_source(dest, folder.manifest["game_id"])
                require(reread.digest == folder.digest and reread.payload == folder.payload
                        and reread.source_hash == sha(raw), "HASH_MISMATCH", "Export PSU readback differs")
                sync_directory(dest.parent)
            except BaseException:
                if created:
                    dest.unlink()
                raise
            return {"digest": folder.digest, "bytes": sum(map(len, folder.payload.values())),
                    "container_bytes": len(raw), "container_sha256": sha(raw),
                    "format": psu.FORMAT, "normalized_metadata": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, help="Private app/local storage root outside version control")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("inspect")
    p.add_argument("source", type=Path)
    p.add_argument("--expected-id")
    p = commands.add_parser("import")
    p.add_argument("source", type=Path)
    p.add_argument("--slot", required=True)
    p.add_argument("--expected-id", required=True)
    for cmd in ("current", "backup", "restore", "export"):
        p = commands.add_parser(cmd)
        p.add_argument("--slot", required=True)
        if cmd == "restore":
            p.add_argument("--backup", required=True)
        if cmd == "export":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--format", choices=(FORMAT, "psu"), default=FORMAT)
            p.add_argument("--root-name", help="Explicit PSU root; metadata normalized, payload preserved")
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            obj = inspect_source(args.source, args.expected_id)
            hash_key = "manifest_source_sha256" if obj.source_format == FORMAT else "source_container_sha256"
            result = {"format": obj.source_format, "game_id": obj.manifest["game_id"], "identity_basis": obj.identity_basis,
                      "region": "DECLARED_ID_MATCH" if args.expected_id else "DECLARED_ID_UNCHECKED",
                      "manifest_sha256": obj.digest, hash_key: obj.source_hash,
                      "entries": len(obj.payload), "bytes": sum(map(len, obj.payload.values()))}
        else:
            require(args.store is not None, "STORE_REQUIRED", "--store path required")
            store = Store(args.store)
            if args.command == "import":
                result = store.import_source(args.source, args.slot, args.expected_id)
            elif args.command == "backup":
                result = {"backup": store.backup(args.slot)}
            elif args.command == "restore":
                result = store.restore(args.slot, args.backup)
            elif args.command == "export":
                if args.format == "psu":
                    require(args.root_name is not None, "REGION_UNKNOWN", "Explicit PSU root name required")
                    result = store.export_psu(args.slot, args.out, args.root_name)
                else:
                    require(args.root_name is None, "INVALID_ID", "Root name applies only to PSU export")
                    result = store.export(args.slot, args.out)
            else:
                result = {"pointer": store.current(args.slot)}
        print(json.dumps({"status": "PASS", "operation": args.command, **result, "in_game_verified": False}, sort_keys=True))
        return 0
    except SaveError as exc:
        print(json.dumps({"status": "BLOCKED" if exc.code in {"UNSUPPORTED", "REGION_UNKNOWN"} else "FAIL",
                          "code": exc.code, "detail": str(exc), "in_game_verified": False}, sort_keys=True))
        return 2
    except OSError as exc:
        print(json.dumps({"status": "FAIL", "code": "NO_SPACE" if exc.errno == errno.ENOSPC else "IO_ERROR",
                          "errno": exc.errno, "in_game_verified": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
