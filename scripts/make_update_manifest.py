#!/usr/bin/env python3
"""生成商家 App 更新清单 update.json 与 SHA-256（F-M015）。

用法：
  python scripts/make_update_manifest.py \
      --apk app/backend/mobile/build/SomniaStation-1.3.0-stable.apk \
      --version-code 7 --version-name 1.3.0 \
      --channel stable --min-version-code 6 \
      --notes "修复……；新增……" \
      --repo xiaoheiyaya/somnia_-station

输出默认写到 APK 同目录的 update.json；可用 --output 指定。脚本只读取 APK，
不上传、不保存任何凭据。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sys

VERSION_NAME = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")
REPO = re.compile(r"^[0-9A-Za-z_.-]+/[0-9A-Za-z_.-]+$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_APK_BYTES = 20 * 1024 * 1024
MAX_NOTES_CHARS = 2000


def fail(message: str) -> None:
    print("错误：" + message, file=sys.stderr)
    raise SystemExit(2)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 Gitee Release 的商家 App update.json")
    parser.add_argument("--apk", required=True, help="已签名 APK 路径")
    parser.add_argument("--version-code", required=True, type=int, help="严格递增的正整数")
    parser.add_argument("--version-name", required=True, help="语义化版本，如 1.3.0 或 1.3.1-beta.1")
    parser.add_argument("--channel", required=True, choices=("stable", "beta"))
    parser.add_argument("--min-version-code", required=True, type=int,
                        help="最低可继续使用的 versionCode；应显式填写当前 stable 的 versionCode，只有强制更新时才提高")
    parser.add_argument("--notes", default="", help="纯文本更新说明（≤2000 字）")
    parser.add_argument("--notes-file", default=None, help="从 UTF-8 文本文件读取更新说明")
    parser.add_argument("--repo", required=True, help="公开 Release 仓库 owner/repo")
    parser.add_argument("--published-at", default=None, help="ISO 8601 发布时间；默认当前 UTC+8")
    parser.add_argument("--output", default=None, help="默认与 APK 同目录的 update.json")
    parser.add_argument("--sha256-file", action="store_true", help="同时写出 <apk>.sha256")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    apk = Path(args.apk)
    if not apk.is_file():
        fail("APK 不存在：%s" % apk)
    if apk.stat().st_size <= 0 or apk.stat().st_size > MAX_APK_BYTES:
        fail("APK 大小不在允许范围（1..20 MB）")
    if args.version_code <= 0:
        fail("versionCode 必须是正整数")
    if not VERSION_NAME.match(args.version_name):
        fail("versionName 格式不合法")
    if not REPO.match(args.repo):
        fail("仓库必须是 owner/repo")
    min_version = args.min_version_code
    if min_version < 0 or min_version > args.version_code:
        fail("minVersionCode 必须在 0..versionCode 之间")

    notes = args.notes
    if args.notes_file:
        notes = Path(args.notes_file).read_text(encoding="utf-8")
    notes = notes.strip()
    if len(notes) > MAX_NOTES_CHARS:
        fail("更新说明不能超过 %d 字" % MAX_NOTES_CHARS)

    published = args.published_at
    if not published:
        published = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")

    digest = hashlib.sha256()
    with apk.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    sha256 = digest.hexdigest()
    if not SHA256.match(sha256):
        fail("SHA-256 计算失败")

    apk_name = "SomniaStation-%s.apk" % args.version_name
    if apk.name != apk_name:
        print("提示：APK 文件名建议为 %s（当前 %s）" % (apk_name, apk.name), file=sys.stderr)
    manifest = {
        "versionCode": args.version_code,
        "versionName": args.version_name,
        "minVersionCode": min_version,
        "channel": args.channel,
        "apkUrl": "https://gitee.com/%s/releases/download/v%s/%s"
        % (args.repo, args.version_name, apk_name),
        "sha256": sha256,
        "size": apk.stat().st_size,
        "notes": notes,
        "publishedAt": published,
    }
    output = Path(args.output) if args.output else apk.with_name("update.json")
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("已生成 %s" % output)
    print("APK 大小：%d 字节；SHA-256：%s" % (manifest["size"], sha256))
    print("下一步：在 Gitee 仓库创建 tag v%s，上传 %s 与 update.json；%s 渠道的 prerelease=%s"
          % (args.version_name, apk.name, args.channel,
             "true" if args.channel == "beta" else "false"))

    if args.sha256_file:
        sha_path = output.with_name(apk_name + ".sha256")
        sha_path.write_text("%s  %s\n" % (sha256, apk_name), encoding="utf-8", newline="\n")
        print("已生成 %s" % sha_path)


if __name__ == "__main__":
    main()
