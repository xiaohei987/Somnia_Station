"""顾客呼叫服务（P1 / M2）与其商家端处理。"""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query

from .. import config, db, domain
from ..deps import require_merchant, require_table_session
from ..errors import ApiError, E_COOLDOWN, E_NOT_FOUND, ok
from ..schemas import ServiceCallCreate
from ..serializers import service_call_dto
from ..utils import iso, now_iso, short_id, utcnow

router = APIRouter()


@router.post("/service-calls", summary="顾客呼叫服务（带冷却）")
def create_call(body: ServiceCallCreate, session=Depends(require_table_session)):
    from ..utils import parse_iso

    call_id = short_id("sc", 8)
    now = now_iso()
    kind = body.kind or "service"
    # 按桌台和类型限流，避免多个会话绕过冷却；结账与普通呼叫互不干扰。
    # 检查和插入在同一写事务中，避免并发重复呼叫。
    with db.write() as conn:
        last = conn.execute(
            "SELECT created_at FROM service_calls WHERE table_id=? AND kind=? ORDER BY created_at DESC LIMIT 1",
            (session["table_id"], kind),
        ).fetchone()
        created = parse_iso(last["created_at"]) if last else None
        if created and (utcnow() - created) < timedelta(seconds=config.SERVICE_CALL_COOLDOWN_SECONDS):
            raise ApiError(E_COOLDOWN, "已通知服务员，请稍候（%d 秒内不可重复呼叫）" % config.SERVICE_CALL_COOLDOWN_SECONDS)
        conn.execute(
            "INSERT INTO service_calls (id, store_id, table_id, session_id, kind, status, note, created_at)"
            " VALUES (?,?,?,?,?,'pending',?,?)",
            (call_id, session["store_id"], session["table_id"], session["id"], kind, body.note or "", now),
        )
    domain.emit_event(session["store_id"], "service_call.created", "", {"callId": call_id, "tableId": session["table_id"]})
    result = service_call_dto(db.query_one("SELECT * FROM service_calls WHERE id=?", (call_id,)))
    result["cooldownSeconds"] = config.SERVICE_CALL_COOLDOWN_SECONDS
    return ok(result)


@router.get("/merchant/service-calls", summary="呼叫列表")
def list_calls(status: Optional[str] = Query(default=None), staff=Depends(require_merchant)):
    sql = "SELECT * FROM service_calls WHERE store_id=?"
    params = [staff["store_id"]]
    if status in ("pending", "resolved"):
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY created_at DESC LIMIT 100"
    rows = db.query_all(sql, params)
    return ok({"list": [service_call_dto(r) for r in rows], "total": len(rows)})


@router.post("/merchant/service-calls/{call_id}/resolve", summary="标记已处理")
def resolve_call(call_id: str, staff=Depends(require_merchant)):
    call = db.query_one("SELECT * FROM service_calls WHERE id=? AND store_id=?", (call_id, staff["store_id"]))
    if not call:
        raise ApiError(E_NOT_FOUND, "呼叫不存在")
    db.execute("UPDATE service_calls SET status='resolved', resolved_at=? WHERE id=?", (now_iso(), call_id))
    return ok(service_call_dto(db.query_one("SELECT * FROM service_calls WHERE id=?", (call_id,))))
