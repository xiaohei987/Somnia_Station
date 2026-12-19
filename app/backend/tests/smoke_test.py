"""端到端冒烟测试：覆盖 PRD 主流程（扫码 → 菜单 → 下单 → 接单 → 完成 → 统计）。

用法：先 `python run.py`，再 `python tests/smoke_test.py [http://127.0.0.1:8000]`
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
# 仅允许 http/https 目标，避免误将本地文件等 scheme 当作服务端点
if not BASE.startswith(("http://", "https://")):
    print("目标必须以 http:// 或 https:// 开头，例如：python tests/smoke_test.py http://127.0.0.1:8000")
    sys.exit(2)
API = BASE + "/api/v1"
PASSED = []
FAILED = []

# Windows 控制台默认 GBK，强制 UTF-8 输出，避免打印中文/符号报错
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass


def call(method: str, path: str, body: Optional[Dict[str, Any]] = None, token: Optional[str] = None,
         raw: bool = False) -> Tuple[int, Any]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = response.read()
            if raw:
                return response.status, payload
            return response.status, json.loads(payload.decode("utf-8"))
    except urllib.error.HTTPError as error:
        text = error.read().decode("utf-8", "ignore")
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, {"raw": text}


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASSED.append(name)
        print("  ✅ %s" % name)
    else:
        FAILED.append("%s %s" % (name, detail))
        print("  ❌ %s %s" % (name, detail))


def code_of(payload) -> int:
    return payload.get("code") if isinstance(payload, dict) else -999


def main() -> int:
    print("=> 目标：%s" % BASE)

    print("\n[1] 健康检查与桌台信息")
    status, payload = call("GET", "/health")
    check("健康检查返回 200", status == 200, str(status))
    status, payload = call("GET", "/tables/t-a1b2c3")
    check("桌台码解析成功", code_of(payload) == 0, str(payload)[:200])
    check("桌台返回桌名", code_of(payload) == 0 and payload["data"]["table"]["name"] == "3号桌")
    status, payload = call("GET", "/tables/t-not-exist")
    check("无效桌台码返回 4041", code_of(payload) == 4041, str(payload)[:120])

    print("\n[2] 顾客扫码会话 + 菜单")
    status, payload = call("POST", "/sessions", {"tableCode": "t-a1b2c3", "deviceInfo": {"ua": "smoke"}})
    check("会话建立成功", code_of(payload) == 0, str(payload)[:200])
    table_token = payload["data"]["tableToken"] if code_of(payload) == 0 else None
    check("会话返回桌台与门店", code_of(payload) == 0 and payload["data"]["store"]["name"])
    status, payload = call("GET", "/menu")
    check("菜单返回分类", code_of(payload) == 0 and len(payload["data"]["categories"]) >= 3)
    dishes = [d for c in payload["data"]["categories"] for d in c["dishes"]]
    check("菜单含菜品", len(dishes) >= 10, str(len(dishes)))
    check("下架菜品不出现在顾客菜单", all(d["status"] != "off" for d in dishes))
    soldout = [d for d in dishes if d["status"] == "soldout"]
    check("售罄菜品带售罄标记", bool(soldout) and soldout[0]["soldOut"] is True)

    print("\n[3] 顾客下单")
    normal = [d for d in dishes if d["status"] == "on"][:2]
    # 种子菜品全部带必选辣度规格（ADR-0004 D8）：下单需带任一在售 skuId
    def sku_of(dish):
        return (dish.get("skus") or [{}])[0].get("skuId", "")
    items = [{"dishId": normal[0]["id"], "skuId": sku_of(normal[0]), "quantity": 2, "confirmedPrice": (normal[0].get("skus") or [normal[0]])[0]["price"]},
             {"dishId": normal[1]["id"], "skuId": sku_of(normal[1]), "quantity": 1, "confirmedPrice": (normal[1].get("skus") or [normal[1]])[0]["price"]}]
    expect_total = normal[0]["price"] * 2 + normal[1]["price"]
    status, payload = call("POST", "/orders", {"items": items, "diners": 3, "note": "不要香菜",
                                               "clientOrderNo": "smoke-1"}, table_token)
    check("下单成功", code_of(payload) == 0, str(payload)[:300])
    order = payload["data"] if code_of(payload) == 0 else {}
    check("线下模式直接进待接单", order.get("status") == "pending_accept", str(order.get("status")))
    check("服务端计算金额正确", order.get("amount", {}).get("total") == expect_total,
          "%s vs %s" % (order.get("amount", {}).get("total"), expect_total))
    check("订单绑定桌台", (order.get("table") or {}).get("name") == "3号桌")

    status, payload = call("POST", "/orders", {"items": items, "diners": 3, "clientOrderNo": "smoke-1"}, table_token)
    check("同一 clientOrderNo 幂等返回原单", code_of(payload) == 0 and payload["data"]["orderId"] == order.get("orderId"))

    if soldout:
        status, payload = call("POST", "/orders", {"items": [{"dishId": soldout[0]["id"], "skuId": sku_of(soldout[0]), "quantity": 1}]}, table_token)
        check("售罄菜下单被拦截（1001）", code_of(payload) == 1001, str(payload)[:120])

    status, payload = call("GET", "/orders/" + order["orderId"], token=table_token)
    check("顾客可查本桌订单", code_of(payload) == 0)
    check("订单详情含时间线", len(payload["data"].get("timeline", [])) >= 1)

    print("\n[4] 越权校验")
    status, payload = call("POST", "/sessions", {"tableCode": "t-d4e5f6"})
    other_token = payload["data"]["tableToken"]
    status, payload = call("GET", "/orders/" + order["orderId"], token=other_token)
    check("其他桌会话查不到本桌订单（4040）", code_of(payload) == 4040, str(payload)[:120])
    status, payload = call("GET", "/menu", token=None)
    check("无 token 也能看菜单（只读）", code_of(payload) == 0)

    print("\n[5] 商家登录与订单流转")
    status, payload = call("POST", "/auth/merchant/login", {"username": "manager", "password": "manager123"})
    check("商家登录成功", code_of(payload) == 0, str(payload)[:200])
    merchant_token = payload["data"]["accessToken"]

    status, payload = call("POST", "/auth/merchant/login", {"username": "staff", "password": "staff123"})
    # 统一商家账号（ADR-0003 / F-M011）：店员角色账号已不存在，未知账号与停用账号同返 4010
    check("未知/遗留账号登录被拒（4010）", code_of(payload) == 4010, str(payload)[:120])

    status, payload = call("POST", "/auth/merchant/login", {"username": "manager", "password": "bad"})
    check("错误密码被拒（4010）", code_of(payload) == 4010)

    status, payload = call("GET", "/merchant/orders?status=pending_accept", token=merchant_token)
    check("商家待接单列表含新订单", code_of(payload) == 0 and payload["data"]["total"] >= 1)

    _, snapshot = call("GET", "/merchant/tables", token=merchant_token)
    order_table = next(t for t in snapshot["data"]["list"] if t["name"] == "3号桌")
    check("下单后桌台置为就餐中", order_table["status"] == "dining" and order_table["openOrderCount"] > 0)
    status, payload = call("POST", "/merchant/orders/%s/accept" % order["orderId"], token=merchant_token)
    check("接单成功 → 制作中", code_of(payload) == 0 and payload["data"]["status"] == "cooking", str(payload)[:200])
    check("接单即视为收款（paidAt 写入）", bool(payload["data"].get("paidAt")))

    status, payload = call("POST", "/merchant/orders/%s/complete" % order["orderId"], token=merchant_token)
    check("完成出餐 → 已完成", code_of(payload) == 0 and payload["data"]["status"] == "completed")

    status, payload = call("POST", "/merchant/orders/%s/complete" % order["orderId"], token=merchant_token)
    check("终态不可重复推进（1006）", code_of(payload) == 1006, str(payload)[:120])

    status, payload = call("GET", "/orders/" + order["orderId"], token=table_token)
    check("顾客端看到最新状态", payload["data"]["status"] == "completed")

    print("\n[6] 权限与隔离（FR-M15 / ADR-0003）")
    status, payload = call("POST", "/auth/merchant/login", {"username": "test", "password": "test123?"})
    check("测试员登录成功（isTester）", code_of(payload) == 0 and payload["data"]["user"]["isTester"] is True, str(payload)[:200])
    tester_token = payload["data"]["accessToken"] if code_of(payload) == 0 else None
    status, payload = call("GET", "/merchant/orders", token=tester_token)
    check("测试员仅见隔离测试门店订单", code_of(payload) == 0 and payload["data"]["total"] == 0, str(payload)[:150])
    status, payload = call("POST", "/merchant/test-tools/operations",
                           {"requestId": "smoke-tool-1", "action": "orders"}, token=merchant_token)
    check("统一商家账号不可用测试员工具（4030）", code_of(payload) == 4030, str(payload)[:120])
    status, payload = call("GET", "/merchant/stats/summary", token=merchant_token)
    check("店长可看今日概览", code_of(payload) == 0 and payload["data"]["orderCount"] >= 1)
    status, payload = call("PUT", "/merchant/store", {"name": "改名测试"}, token=tester_token)
    # 测试员改门店只作用于隔离测试门店（服务端按资源所属门店隔离，ADR-0003）
    check("测试员改门店仅作用于测试门店",
          code_of(payload) == 0 and payload["data"]["id"] == "somnia_isolated_test_store", str(payload)[:150])

    print("\n[7] 菜品状态与顾客端联动（≤10s 生效）")
    status, payload = call("GET", "/merchant/dishes", token=merchant_token)
    target = payload["data"]["list"][0]
    call("PATCH", "/merchant/dishes/%s/status" % target["id"], {"status": "soldout"}, token=merchant_token)
    status, payload = call("GET", "/menu")
    found = [d for c in payload["data"]["categories"] for d in c["dishes"] if d["id"] == target["id"]]
    check("售罄后顾客端立即标记售罄", bool(found) and found[0]["status"] == "soldout")
    call("PATCH", "/merchant/dishes/%s/status" % target["id"], {"status": "on"}, token=merchant_token)

    print("\n[8] 统计口径")
    status, payload = call("GET", "/merchant/stats/dishes/top?range=today&limit=5", token=merchant_token)
    check("菜品 TOP 有数据", code_of(payload) == 0 and len(payload["data"]["list"]) >= 1)
    status, payload = call("GET", "/merchant/stats/revenue", token=merchant_token)
    check("营收趋势可查", code_of(payload) == 0 and "series" in payload["data"])

    print("\n[9] 桌台与二维码")
    status, payload = call("GET", "/merchant/tables", token=merchant_token)
    tables = payload["data"]["list"]
    check("桌台列表", code_of(payload) == 0 and len(tables) >= 5)
    table_id = order_table["id"]
    settled = next(t for t in tables if t["id"] == table_id)
    check("到店付已收款且完成出餐后空闲", settled["status"] == "free" and settled["openOrderCount"] == 0)
    status, payload = call("GET", "/merchant/tables/%s/qrcode" % table_id, token=merchant_token)
    check("二维码接口返回 SVG", code_of(payload) == 0 and payload["data"]["svg"].startswith("<svg"))
    check("二维码指向 /t/<code>", "/t/" + payload["data"]["tableCode"] in payload["data"]["url"])
    status, png = call("GET", "/merchant/tables/%s/qrcode.png" % table_id, token=merchant_token, raw=True)
    check("二维码 PNG 可下载", status == 200 and png[:8] == b"\x89PNG\r\n\x1a\n", str(status))
    status, payload = call("POST", "/merchant/tables/%s/release" % table_id, token=merchant_token)
    check("桌台释放回空闲", code_of(payload) == 0 and payload["data"]["status"] == "free")

    print("\n[10] 事件轮询（新单提醒）")
    status, payload = call("GET", "/merchant/orders/events?first=true", token=merchant_token)
    check("首次轮询返回游标", code_of(payload) == 0 and payload["data"]["firstPoll"] is True)
    cursor = payload["data"]["cursor"]
    call("POST", "/orders", {"items": [{"dishId": normal[0]["id"], "skuId": sku_of(normal[0]), "quantity": 1, "confirmedPrice": (normal[0].get("skus") or [normal[0]])[0]["price"]}], "clientOrderNo": "smoke-2"}, table_token)
    status, payload = call("GET", "/merchant/orders/events?since=%d" % cursor, token=merchant_token)
    events = payload["data"]["events"] if code_of(payload) == 0 else []
    check("轮询能拿到 order.created 事件", any(e["type"] == "order.created" for e in events), str(events)[:200])

    print("\n[11] 呼叫服务与冷却")
    status, payload = call("POST", "/service-calls", {"kind": "service"}, token=table_token)
    check("呼叫服务成功", code_of(payload) == 0, str(payload)[:150])
    status, payload = call("POST", "/service-calls", {"kind": "service"}, token=table_token)
    check("1 分钟内重复呼叫被冷却（1007）", code_of(payload) == 1007, str(payload)[:120])
    status, payload = call("GET", "/merchant/service-calls?status=pending", token=merchant_token)
    check("商家可见呼叫列表", code_of(payload) == 0 and payload["data"]["total"] >= 1)

    print("\n[12] 门店手动上下线校验")
    call("PUT", "/merchant/store", {"open": False}, token=merchant_token)
    status, payload = call("POST", "/orders", {"items": [{"dishId": normal[0]["id"], "skuId": sku_of(normal[0]), "quantity": 1, "confirmedPrice": (normal[0].get("skus") or [normal[0]])[0]["price"]}],
                                               "clientOrderNo": "smoke-3"}, table_token)
    check("门店下线时下单被拦截（1002）", code_of(payload) == 1002, str(payload)[:150])
    call("PUT", "/merchant/store", {"open": True}, token=merchant_token)

    print("\n" + "=" * 60)
    print("通过 %d 项，失败 %d 项" % (len(PASSED), len(FAILED)))
    if FAILED:
        for item in FAILED:
            print("  ✗ " + item)
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
