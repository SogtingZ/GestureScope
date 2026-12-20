"""Edit only existing files of the currently linked Arduino sketch."""
import hashlib
import os
from pathlib import Path
import tempfile
import threading

from .build_service import snapshot_files

_lock = threading.Lock()
MAX_BYTES = 1024 * 1024


class Conflict(ValueError):
    pass


def edit(root: Path, name: str, expected: str | None = None, content: str = "", backup: Path | None = None):
    with _lock:
        path = next((p for p in snapshot_files(root) if p.name == name and not p.is_symlink()), None)
        if not path or path.resolve().parent != root.resolve() or path.stat().st_size > MAX_BYTES:
            raise ValueError("只能编辑已链接目录中的现有源码文件，最大 1 MiB")
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        if expected is not None:
            if expected != sha:
                raise Conflict("磁盘版本已变化，保留了网页草稿。请复制草稿后重新载入并合并。")
            new = content.replace("\r\n", "\n")
            if b"\r\n" in raw:
                new = new.replace("\n", "\r\n")
            data = new.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
            if len(data) > MAX_BYTES or b"\0" in data:
                raise ValueError("源码过大或含有空字节")
            backup.mkdir(parents=True, exist_ok=True)
            (backup / (sha + ".bak")).write_bytes(raw)
            with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
                target = Path(tmp.name)
                tmp.write(data)
            try:
                if path.is_symlink() or path.read_bytes() != raw:
                    raise Conflict("文件已被其他程序改动，保存已取消")
                target.chmod(path.stat().st_mode & 0o777)
                os.replace(target, path)
            finally:
                target.unlink(missing_ok=True)
            raw, sha = data, hashlib.sha256(data).hexdigest()
        return {"name": name, "sha": sha, "content": raw.decode("utf-8-sig").replace("\r\n", "\n")}
