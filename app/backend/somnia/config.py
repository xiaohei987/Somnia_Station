"""全局配置：所有可变项集中在环境变量 + data/config.json 里，不改代码即可上线。"""
from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path

# 打包成 exe 后（PyInstaller），程序目录= exe 所在目录；开发时= backend/
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent

BASE_DIR = APP_DIR
STATIC_DIR = Path(os.environ.get("SOMNIA_STATIC_DIR", str(APP_DIR / "static")))
DATA_DIR = Path(os.environ.get("SOMNIA_DATA_DIR", str(APP_DIR / "data")))
DB_PATH = Path(os.environ.get("SOMNIA_DB", str(DATA_DIR / "somnia.db")))
UPLOAD_DIR = DATA_DIR / "uploads"
LOG_DIR = DATA_DIR / "logs"
SECRET_FILE = DATA_DIR / "secret.key"

HOST = os.environ.get("SOMNIA_HOST", "0.0.0.0")
PORT = int(os.environ.get("SOMNIA_PORT", "8000"))

# 桌台二维码里写入的点餐地址前缀，如 http://10.234.104.6:8000
# 留空 = 运行时按请求 Host 自动推断（手机扫码场景下最省事）
PUBLIC_BASE_URL = os.environ.get("SOMNIA_PUBLIC_BASE_URL", "").rstrip("/")

# 桌台匿名会话有效期（小时）。PRD W001 要求 30 分钟内重进保留购物车，会话给足 4 小时
TABLE_SESSION_TTL_HOURS = int(os.environ.get("SOMNIA_TABLE_TTL_HOURS", "4"))
# 商家登录态有效期（小时）
MERCHANT_TOKEN_TTL_HOURS = int(os.environ.get("SOMNIA_MERCHANT_TTL_HOURS", "12"))
# 呼叫服务冷却（秒）
SERVICE_CALL_COOLDOWN_SECONDS = int(os.environ.get("SOMNIA_CALL_COOLDOWN", "60"))
# 上传图片大小上限（字节）
UPLOAD_MAX_BYTES = int(os.environ.get("SOMNIA_UPLOAD_MAX", str(5 * 1024 * 1024)))
# 时区：营业时间判断、统计「今日」均按此偏移。门店在国内，默认 +08:00
TZ_OFFSET_MINUTES = int(os.environ.get("SOMNIA_TZ_OFFSET_MINUTES", "480"))


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)


def token_secret() -> str:
    """签名密钥：首次启动随机生成并落盘，重启后 token 不失效。"""
    ensure_dirs()
    if SECRET_FILE.exists():
        value = SECRET_FILE.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(value, encoding="utf-8")
    overrides = DATA_DIR / "config.json"
    if not overrides.exists():
        overrides.write_text(json.dumps({"note": "运行期配置覆盖，可放 publicBaseUrl 等"}, ensure_ascii=False, indent=2), encoding="utf-8")
    return value

MERCHANT_SESSION_IDLE_DAYS = int(os.environ.get("SOMNIA_MERCHANT_IDLE_DAYS", "30"))
MERCHANT_SESSION_ABSOLUTE_DAYS = int(os.environ.get("SOMNIA_MERCHANT_ABSOLUTE_DAYS", "90"))

# ---- 商家 App 更新服务（F-M015）----
# 公开 Release 仓库 owner/repo；APK 与 update.json 由发布流程上传到 Gitee。
APP_UPDATE_REPO = os.environ.get("SOMNIA_APP_UPDATE_REPO", "xiaoheiyaya/somnia_-station").strip()
# 进程内缓存秒数；上游失败时最多返回该时长内的旧缓存（默认 24 小时）。
APP_UPDATE_CACHE_TTL_SECONDS = int(os.environ.get("SOMNIA_APP_UPDATE_CACHE_TTL", "300"))
APP_UPDATE_STALE_SECONDS = int(os.environ.get("SOMNIA_APP_UPDATE_STALE_TTL", str(24 * 3600)))
# 关闭后接口返回“暂无可用版本”，用于紧急停止新提示。
APP_UPDATE_ENABLED = os.environ.get("SOMNIA_APP_UPDATE_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")
