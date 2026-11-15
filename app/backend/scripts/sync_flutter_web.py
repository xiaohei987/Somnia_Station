"""同步 Flutter Web 构建产物到后端托管目录（ADR-0004 D2/D6）。

用法（在仓库任意目录执行）：
    python app/backend/scripts/sync_flutter_web.py
    python app/backend/scripts/sync_flutter_web.py --source <flutter_build_dir>

行为：
- 源目录默认 <repo>/web/build/web，目标 <repo>/app/backend/static/flutter/；
- 全量镜像：先清空目标目录再拷贝，避免陈旧产物残留；
- 跳过 flutter_service_worker.js（顾客端暂不启用 SW，ADR-0004 D6）；
- 产物不入库（.gitignore 已登记 app/backend/static/flutter/）。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE = REPO_ROOT / "web" / "build" / "web"
TARGET = REPO_ROOT / "app" / "backend" / "static" / "flutter"
SKIP = {"flutter_service_worker.js"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE,
                        help="Flutter Web 构建产物目录（默认 web/build/web）")
    args = parser.parse_args()

    source: Path = args.source.resolve()
    if not (source / "index.html").is_file():
        print("[ERROR] %s 不是 Flutter Web 构建产物（缺 index.html）。" % source)
        print("先执行：cd web && flutter build web")
        return 1

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    if TARGET.exists():
        shutil.rmtree(TARGET)
    shutil.copytree(source, TARGET, ignore=shutil.ignore_patterns(*SKIP))

    copied = sorted(p.name for p in TARGET.iterdir())
    skipped = [name for name in SKIP if (source / name).is_file()]
    print("[OK] 同步完成：%s -> %s" % (source, TARGET))
    print("     顶层产物：%s" % ", ".join(copied))
    if skipped:
        print("     已跳过：%s（顾客端暂不启用 SW）" % ", ".join(skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
