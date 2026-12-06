from hashlib import sha256
import json

from . import relay
from .engine import evaluate
from .stock import bounded_int, bounded_text, effective_minute


def _keys(payload, context):
    actor = bounded_text(context.get("actor", "demo-viewer"), "预约人")
    request = bounded_text(payload.get("reference"), "领用流水")
    identifier = "YC-RES-" + sha256(json.dumps([actor, request]).encode()).hexdigest()[:24]
    return identifier, actor, request


def _reserve(payload, records, policy, context, key, actor, request, minute):
    result = evaluate(payload, records, policy, context)
    if not result["items"]:
        raise ValueError("现有库存与预算内没有覆盖全部路线的搭配")
    desired = payload.get("choice")
    chosen = next((item for item in result["items"] if desired is None or item["id"] == desired), None)
    if not chosen:
        raise ValueError("选定托衬组合已不可预约")
    hold = bounded_int(policy["hold_minutes"], "预约续期分钟", 1, 120)
    reservation = {"id": key, "kind": "reservation", "status": "held", "actor": actor, "reference": request,
                   "expires": minute + hold, "allocation": chosen["allocation"],
                   "total_price_cents": chosen["total_price_cents"]}
    return {"changes": [reservation], "response": reservation}


def apply(command, payload, records, policy, context):
    if command in relay.COMMANDS:
        return relay.apply(command, payload, records, policy, context)
    key, actor, request = _keys(payload, context)
    minute = effective_minute(payload, context)
    old = next((row for row in records if row["id"] == key and row.get("kind") == "reservation"), None)
    if command == "reserve_bundle":
        if old and (old["status"] != "held" or old["expires"] > minute):
            return {"response": old}
        return _reserve(payload, records, policy, context, key, actor, request, minute)
    if command not in {"issue_bundle", "release_bundle"}:
        raise ValueError("未知托衬预约操作")
    if not old:
        raise ValueError("没有此人对应的预约")
    status = "issued" if command == "issue_bundle" else "released"
    if old["status"] == status:
        return {"response": old}
    if old["status"] != "held" or old["expires"] <= minute:
        raise ValueError("预约已失效或已经领用")
    changed = {**old, "status": status, "changed_minute": minute}
    return {"changes": [changed], "response": changed}
