#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""从 QQ 客户端的表情资源目录批量导出 GIF 到 dist/。

不带参数时自动定位本机 QQ 数据目录，导出其中全部表情：
已存在且与源一致的 GIF 保持不变，源已更新的表情默认跳过，加 --force 重建。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST_NAME = "manifest.json"
INDEX_NAME = "index.json"
PARAMS_VERSION = 1
MS_TOLERANCE = 60

RESOURCE_DIR = "nt_data/Emoji/BaseEmojiSyastems/EmojiSystermResource"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
GIF_SIGNATURES = (b"GIF87a", b"GIF89a")
FILTER = (
    "split[a][b];"
    "[a]palettegen=stats_mode=diff:reserve_transparent=1[p];"
    "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle"
)


def parse_ids(text: str) -> list[int]:
    ids: set[int] = set()
    for part in re.split(r"[,\s]+", text.strip()):
        if not part:
            continue
        if "-" in part:
            start, end = (int(value) for value in part.split("-", 1))
            if start > end:
                start, end = end, start
            ids.update(range(start, end + 1))
        else:
            ids.add(int(part))
    return sorted(ids)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def png_info(path: Path) -> dict | None:
    frames = 0
    total_ms = 0.0
    width = height = 0
    try:
        handle = path.open("rb")
    except OSError:
        return None
    with handle:
        if handle.read(8) != PNG_SIGNATURE:
            return None
        while True:
            head = handle.read(8)
            if len(head) < 8:
                break
            length = struct.unpack(">I", head[:4])[0]
            chunk = head[4:8]
            data = handle.read(length)
            handle.read(4)
            if chunk == b"IHDR":
                if len(data) < 8:
                    return None
                width, height = struct.unpack(">II", data[:8])
            elif chunk == b"fcTL":
                if len(data) < 24:
                    return None
                numerator, denominator = struct.unpack(">HH", data[20:24])
                total_ms += numerator / (denominator or 100) * 1000
                frames += 1
            elif chunk == b"IEND":
                break
    if not width or not height:
        return None
    return {
        "format": "apng" if frames > 1 else "png",
        "frames": max(frames, 1),
        "ms": round(total_ms),
        "width": width,
        "height": height,
    }


def gif_info(path: Path) -> dict | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:6] not in GIF_SIGNATURES or len(data) < 13:
        return None
    width, height, packed = struct.unpack("<HHB", data[6:11])
    offset = 13
    if packed & 0x80:
        offset += 3 * (2 << (packed & 7))
    frames = 0
    total_cs = 0
    delay_cs = 0
    size = len(data)
    while offset < size:
        marker = data[offset]
        if marker == 0x21:
            if offset + 2 > size:
                break
            label = data[offset + 1]
            offset += 2
            if offset >= size:
                break
            block = data[offset]
            if label == 0xF9 and block >= 4 and offset + 5 <= size:
                delay_cs = struct.unpack("<H", data[offset + 2 : offset + 4])[0]
            offset += 1 + block
            while offset < size and data[offset]:
                offset += 1 + data[offset]
            offset += 1
        elif marker == 0x2C:
            if offset + 10 > size:
                break
            local_packed = data[offset + 9]
            offset += 10
            if local_packed & 0x80:
                offset += 3 * (2 << (local_packed & 7))
            offset += 1
            while offset < size and data[offset]:
                offset += 1 + data[offset]
            offset += 1
            frames += 1
            total_cs += delay_cs if delay_cs else 10
            delay_cs = 0
        else:
            break
    if not frames:
        return None
    return {
        "format": "gif",
        "frames": frames,
        "ms": total_cs * 10,
        "width": width,
        "height": height,
    }


def asset_info(path: Path) -> dict | None:
    return gif_info(path) or png_info(path)


def make_record(info: dict, digest: str, target: Path) -> dict:
    return {
        "params": PARAMS_VERSION,
        "source": info["format"],
        "sha256": digest,
        "frames": info["frames"],
        "ms": info["ms"],
        "bytes": target.stat().st_size,
    }


def candidate_roots() -> list[Path]:
    home = Path.home()
    if sys.platform == "darwin":
        return [
            home / "Library/Containers/com.tencent.qq/Data/Library/Application Support/QQ",
            home / "Library/Application Support/QQ",
        ]
    if sys.platform.startswith("win"):
        roots = [
            Path(os.environ[key]) / "Tencent/QQ"
            for key in ("APPDATA", "LOCALAPPDATA")
            if os.environ.get(key)
        ]
        return roots + [home / "Documents/Tencent Files"]
    return [
        home / ".config/QQ",
        home / ".local/share/QQ",
        home / "Documents/Tencent Files",
    ]


def is_face_id(name: str) -> bool:
    return name.isascii() and name.isdigit()


def count_faces(directory: Path) -> int:
    return sum(1 for entry in directory.iterdir() if entry.is_dir() and is_face_id(entry.name))


def find_resource_dirs() -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for root in candidate_roots():
        if not root.is_dir():
            continue
        for pattern in (
            f"nt_qq_*/{RESOURCE_DIR}",
            f"nt_qq/{RESOURCE_DIR}",
            f"nt_qq/global/{RESOURCE_DIR}",
            f"**/{RESOURCE_DIR}",
        ):
            for path in root.glob(pattern):
                if path.is_dir() and path not in seen:
                    seen.add(path)
                    found.append(path)
    return found


def resolve_source(explicit: str | None) -> Path:
    if explicit:
        base = Path(explicit).expanduser()
    else:
        env = os.environ.get("CQFACE_SRC")
        if env:
            base = Path(env).expanduser()
        else:
            found = find_resource_dirs()
            if not found:
                sys.exit(
                    "未找到 QQ 表情资源目录。请用 --src 指定，"
                    f"或设置 CQFACE_SRC 为包含 {RESOURCE_DIR} 的目录"
                )
            base = max(found, key=count_faces)
    if not base.is_dir():
        sys.exit(f"目录不存在：{base}")
    if count_faces(base):
        return base
    nested = sorted(base.glob(f"**/{RESOURCE_DIR}"))
    if nested:
        return max(nested, key=count_faces)
    sys.exit(f"{base} 下没有数字命名的表情目录")


def ensure_ffmpeg() -> str:
    executable = shutil.which("ffmpeg")
    if not executable:
        sys.exit("未找到 ffmpeg，请先安装：https://ffmpeg.org/download.html")
    return executable


def convert(ffmpeg: str, source: Path, target: Path) -> None:
    temp = target.with_name(f"{target.name}.tmp")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-vf",
        FILTER,
        "-loop",
        "0",
        "-f",
        "gif",
        str(temp),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def load_manifest(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data.get("entries") or {}


def flush_manifest(path: Path, entries: dict[str, dict]) -> None:
    payload = {
        "params": PARAMS_VERSION,
        "count": len(entries),
        "entries": dict(sorted(entries.items(), key=lambda item: (len(item[0]), item[0]))),
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def write_index(out_dir: Path, entries: dict[str, dict]) -> int:
    index_path = out_dir / INDEX_NAME
    previous: dict = {}
    if index_path.is_file():
        try:
            previous = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = {}
    faces: dict[str, dict] = {}
    names = sorted(
        (item for item in out_dir.glob("*.gif") if is_face_id(item.stem)),
        key=lambda item: int(item.stem),
    )
    for asset in names:
        info = asset_info(asset)
        if not info:
            continue
        record: dict[str, object] = {
            "width": info["width"],
            "height": info["height"],
            "frames": info["frames"],
            "ms": info["ms"],
            "bytes": asset.stat().st_size,
        }
        if info["format"] == "png":
            record["format"] = "png"
        entry = entries.get(asset.stem)
        if entry:
            record["source"] = entry.get("source", "unknown")
        faces[asset.stem] = record
    generated = previous.get("generated")
    if not generated or previous.get("faces") != faces:
        generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    payload = {
        "generated": generated,
        "count": len(faces),
        "faces": faces,
    }
    index_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return len(faces)


def collect_sources(root: Path, ids: list[int] | None) -> list[tuple[str, Path]]:
    if ids is None:
        ids = sorted(
            int(entry.name)
            for entry in root.iterdir()
            if entry.is_dir() and is_face_id(entry.name)
        )
    sources: list[tuple[str, Path]] = []
    for face_id in ids:
        for relative in ("apng", "png"):
            candidate = root / str(face_id) / relative / f"{face_id}.png"
            if candidate.is_file():
                sources.append((str(face_id), candidate))
                break
    return sources


def main() -> None:
    parser = argparse.ArgumentParser(description="导出 QQ 表情 GIF 到 dist/。")
    parser.add_argument("--src", help=f"表情资源目录，即包含 {RESOURCE_DIR} 的目录")
    parser.add_argument("--out", help="输出目录，默认仓库内 dist/")
    parser.add_argument("--ranges", help="只导出指定 ID，如 419-470,500")
    parser.add_argument("--force", action="store_true", help="用源重建内容有变化的 GIF")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不写文件")
    parser.add_argument(
        "--index-only", action="store_true", help="只重建 index.json，不访问源目录"
    )
    parser.add_argument(
        "--jobs", type=int, default=min(8, os.cpu_count() or 1), help="并发生成数"
    )
    args = parser.parse_args()
    if args.jobs < 1 or args.jobs > 32:
        parser.error("--jobs 需在 1 到 32 之间")

    out_dir = Path(args.out).expanduser().resolve() if args.out else ROOT / "dist"
    manifest_path = (out_dir / MANIFEST_NAME) if args.out else (ROOT / MANIFEST_NAME)

    ids: list[int] | None = None
    if args.ranges:
        try:
            ids = parse_ids(args.ranges)
        except ValueError:
            parser.error(f"--ranges 格式不正确：{args.ranges}")

    sources: list[tuple[str, Path]] = []
    root: Path | None = None
    ffmpeg = "ffmpeg"
    if not args.index_only:
        root = resolve_source(args.src)
        sources = collect_sources(root, ids)
        if not sources:
            sys.exit(f"{root} 下没有找到可导出的表情")
        if not args.dry_run:
            ffmpeg = ensure_ffmpeg()

    manifest = load_manifest(manifest_path)
    pending: dict[str, dict] = dict(manifest)
    initialized = bool(manifest)
    created: list[str] = []
    refreshed: list[str] = []
    unchanged = 0
    outdated: list[str] = []
    downgrade: list[str] = []
    conflict: list[str] = []
    failures: list[str] = []

    def handle(item: tuple[str, Path]) -> tuple:
        face_id, source = item
        target = out_dir / f"{face_id}.gif"
        info = png_info(source)
        if not info:
            return ("failed", face_id, "无法解析源文件")
        digest = sha256_of(source)
        recorded = manifest.get(face_id) or {}
        same_source = (
            recorded.get("sha256") == digest
            and recorded.get("params") == PARAMS_VERSION
        )
        if target.is_file():
            existing = gif_info(target)
            if existing is None:
                if not args.force:
                    return ("conflict", face_id, target)
                existing = None
        else:
            existing = None
        same_output = (
            existing is not None
            and existing["frames"] == info["frames"]
            and abs(existing["ms"] - info["ms"]) <= MS_TOLERANCE
        )
        if not args.force and same_output and same_source:
            return ("unchanged", face_id, recorded)
        if not args.force and same_output and not initialized:
            return ("unchanged", face_id, make_record(info, digest, target))
        if not args.force and existing is not None:
            if info["format"] == "png" and existing["frames"] > 1:
                return ("downgrade", face_id, (info, existing))
            return ("outdated", face_id, (info, existing))
        if args.dry_run:
            return ("created" if existing is None else "refreshed", face_id, (info, existing))
        try:
            convert(ffmpeg, source, target)
        except subprocess.CalledProcessError as error:
            detail = (error.stderr or b"").decode(errors="replace").strip()
            return ("failed", face_id, detail or "ffmpeg 退出码非零")
        return ("created" if existing is None else "refreshed", face_id, make_record(info, digest, target))

    if not args.dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = list(pool.map(handle, sources)) if sources else []

    for status, face_id, payload in results:
        if status in ("created", "refreshed"):
            pending[face_id] = payload
            (created if status == "created" else refreshed).append(face_id)
        elif status == "unchanged":
            unchanged += 1
            if payload:
                pending[face_id] = payload
        elif status == "outdated":
            outdated.append(face_id)
        elif status == "downgrade":
            downgrade.append(face_id)
        elif status == "conflict":
            conflict.append(face_id)
        elif status == "failed":
            failures.append(f"{face_id}: {payload}")

    skipped = len(outdated) + len(downgrade) + len(conflict)
    if root is not None:
        print(f"源目录：{root}")
    print(f"输出目录：{out_dir}")
    print(
        f"条目 {len(sources)}：新增 {len(created)}，重建 {len(refreshed)}，"
        f"无变化 {unchanged}，跳过 {skipped}"
    )
    if created:
        print(f"新增：{', '.join(created)}")
    if refreshed:
        print(f"重建：{', '.join(refreshed)}")
    if outdated:
        print("与源不一致，已跳过（加 --force 重建）：" + ", ".join(sorted(outdated, key=int)))
    if downgrade:
        print(
            "源为静态图而 dist 为动画，已跳过（加 --force 覆盖）："
            + ", ".join(sorted(downgrade, key=int))
        )
    if conflict:
        print(
            "dist 中该文件不是 GIF（PNG 素材），已跳过（加 --force 覆盖）："
            + ", ".join(sorted(conflict, key=int))
        )
    if failures:
        print("失败：")
        for line in failures:
            print(f"  {line}")

    if args.dry_run:
        print("dry-run：未写入任何文件")
        return

    if not args.index_only:
        flush_manifest(manifest_path, pending)
    print(f"索引：{out_dir / INDEX_NAME}（{write_index(out_dir, pending)} 个）")
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
