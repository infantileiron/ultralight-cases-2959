from hashlib import sha256
import json

from app.domain.contracts import RELAY
from app.domain.engine import _route
from app.domain.stock import available_stock, bounded_int, bounded_text, effective_minute

COMMANDS = ("plan_relay", "lock_backup", "record_handover",
            "transfer_bundle", "inspect_bundle", "receive_bundle")


def relay_key(kind, reference, actor=None):
    """交接链按交接流水编号，前后两站不同岗位都能续办同一张单。
    备衬锁带本人身份，别团不能用同一流水读回别人的锁。"""
    raw = json.dumps([actor, kind, reference], ensure_ascii=False, sort_keys=True)
    return "YC-" + {"handover": "HO-", "transfer": "TR-", "inspection": "IN-",
                    "receipt": "RC-", "backup": "BK-"}[kind] + sha256(raw.encode()).hexdigest()[:20]


def _routes(payload):
    raw = payload.get("routes")
    if not isinstance(raw, list) or len(raw) != 2:
        raise ValueError("接用同一片托衬须申报前后两站的路线")
    routes = sorted((_route(route) for route in raw), key=lambda route: route["route"])
    if len({route["route"] for route in routes}) != 2:
        raise ValueError("前后两站运线代号不可重复")
    return routes


def _fits(item, route, margin):
    if item["material"] not in route["materials"] or item["weight_g"] > route["limit"]:
        return False
    for flipped in (False, True):
        if flipped:
            footprint = [item["footprint"][1], item["footprint"][0], item["footprint"][2]]
            cavity = [item["cavity"][1], item["cavity"][0], item["cavity"][2]]
        else:
            footprint, cavity = item["footprint"], item["cavity"]
        clearance = [outer - inner for outer, inner in zip(cavity, route["puppet"])]
        if min(clearance) >= margin and all(a <= b for a, b in zip(footprint, route["case"])):
            return True
    return False


def shared_pieces(routes, records, policy, minute, ignore=()):
    """一片托衬要同时满足前后两站，按片计数，不因两站共用而重复占库。

    ignore 是本人已锁的备衬片号，对本人不算占库，对别团照常扣减。
    """
    margin = bounded_int(policy["min_margin_mm"], "安全余量毫米", 0, 50)
    stock = available_stock(records, minute)
    for hold in records:
        if hold.get("id") in ignore:
            for piece in {selection["id"] for selection in hold.get("allocation", [])}:
                stock[piece] += 1
    allowed = set(policy["allowed_materials"])
    normalized = [route if "materials" in route else _route(route) for route in routes]
    options = []
    for item in records:
        if item.get("kind") != "insert" or stock[item["id"]] <= 0 or item["material"] not in allowed:
            continue
        if all(_fits(item, route, margin) for route in normalized):
            options.append({"id": item["id"], "material": item["material"],
                            "price_cents": item["price_cents"], "weight_g": item["weight_g"]})
    return sorted(options, key=lambda option: (option["price_cents"], option["id"]))


def choose(query, options):
    desired = query.get("choice")
    if desired is None:
        return options[0] if options else None
    chosen = next((option for option in options if option["id"] == desired), None)
    if chosen is None:
        raise ValueError("选定托衬不能同时满足前后两站")
    return chosen


def _backup_holds(records, minute):
    return [row for row in records if row.get("kind") == "backup"
            and row.get("status") in ("held", "issued") and (row.get("status") == "issued" or row["expires"] > minute)]


def advise(payload, records, policy, context):
    minute = effective_minute(payload, context)
    actor = bounded_text(context.get("actor", "demo-viewer"), "交接人")
    reference = bounded_text(payload.get("reference"), "交接流水")
    routes = _routes(payload)
    held = _backup_holds(records, minute)
    own = [row["id"] for row in held if row["actor"] == actor and row["reference"] == reference]
    options = shared_pieces(routes, records, policy, minute, own)
    chosen = choose(payload, options)
    handling = bounded_int(RELAY["handling_minutes"], "转运加验衬分钟", 1, 120)
    back_open = bounded_int(RELAY["back_open_minute"], "后站开场分钟", 0, 10**9)
    lock_deadline = bounded_int(RELAY["lock_deadline_minute"], "锁备衬截止分钟", 0, 10**9)
    fee = bounded_int(RELAY["backup_fee_cents"], "备衬锁价分", 0, 10**7)
    latest_safe = back_open - handling

    handover = payload.get("handover_minute")
    handover = None if handover is None else bounded_int(handover, "还箱交接分钟", 0, 10**9)
    backup = payload.get("backup_locked", False)
    if type(backup) is not bool:
        raise ValueError("backup_locked 须为布尔值")
    backup = backup or bool(own)

    if handover is not None:
        ready = handover + handling
        if ready <= back_open:
            decision, reason = "wait_for_return", "还箱已在时限内，等原件即可，不必花锁价。"
        elif backup:
            decision, reason = "use_backup", "原件赶到也已晚于开场，改用已锁的备衬。"
        elif minute < lock_deadline and chosen:
            decision, reason = "lock_backup", "原件即使现在归还也赶不上开场，须改锁备衬。"
        elif chosen:
            decision, reason = "miss", "锁备衬时限已过，原件又赶不上开场，后站会误场。"
        elif minute < lock_deadline:
            decision, reason = "lock_backup", "原件即使现在归还也赶不上开场，且没有空闲合片，须向别团让步。"
        else:
            decision, reason = "miss", "没有一片能同时满足两站，后站会误场。"
        waiting_saving = fee if ready <= back_open else 0
    else:
        ready = None
        if backup:
            decision, reason = "backup_ready", "备衬已锁，后站可直接用备衬开场。"
        elif chosen is None:
            decision, reason = "miss", "现有没有一片托衬能同时满足两站，后站会误场。"
        elif minute < lock_deadline:
            decision, reason = "lock_backup", "未收到还箱单，九点半后无法再锁，先锁备衬保住开场。"
        else:
            decision, reason = "miss", "已过九点半锁衬时限，原件能否赶上开场已无法兜底。"
        waiting_saving = fee

    return {
        "minute": minute,
        "routes": [route["route"] for route in routes],
        "shared_pieces": options,
        "choice": chosen["id"] if chosen else None,
        "handling_minutes": handling,
        "latest_safe_handover_minute": latest_safe,
        "back_open_minute": back_open,
        "lock_deadline_minute": lock_deadline,
        "backup_fee_cents": fee, "backup_fee_yuan": fee // 100,
        "waiting_saving_cents": waiting_saving,
        "waiting_saving_yuan": waiting_saving // 100,
        "backup_locked": backup,
        "ready_minute": ready,
        "recommendation": decision,
        "reason": reason,
        "miss_when": [
            f"原件在 {latest_safe // 60:02d}:{latest_safe % 60:02d} 之后才还箱，转运加验衬赶不上 "
            f"{back_open // 60:02d}:{back_open % 60:02d} 开场",
            f"九点半（{lock_deadline // 60:02d}:{lock_deadline % 60:02d}）前没有锁备衬，原件又未及时还箱",
            "没有一片托衬能同时满足前后两站，且没有可锁的备衬",
        ],
    }


def plan(payload, records, policy, context):
    return {"payload": payload, "changes": [], "response": advise(payload, records, policy, context)}


def _replay(old):
    return {"changes": [], "response": old}


def _old(records, key, kind):
    return next((row for row in records if row.get("id") == key and row.get("kind") == kind), None)


def _ready(records, reference):
    key = relay_key("handover", reference)
    old = _old(records, key, "handover")
    return None if old is None else old["handover_minute"] + bounded_int(
        RELAY["handling_minutes"], "转运加验衬分钟", 1, 120)


def _lock(payload, records, policy, context, actor, reference, minute):
    key = relay_key("backup", reference, actor)
    old = _old(records, key, "backup")
    if old:
        return _replay(old)
    deadline = bounded_int(RELAY["lock_deadline_minute"], "锁备衬截止分钟", 0, 10**9)
    if minute >= deadline:
        raise ValueError("已过九点半锁备衬时限，备衬已让给别团")
    routes = _routes(payload)
    chosen = choose(payload, shared_pieces(routes, records, policy, minute))
    if chosen is None:
        raise ValueError("现有没有一片备衬能同时满足前后两站")
    fee = bounded_int(RELAY["backup_fee_cents"], "备衬锁价分", 0, 10**7)
    back_open = bounded_int(RELAY["back_open_minute"], "后站开场分钟", 0, 10**9)
    hold = bounded_int(policy["hold_minutes"], "预约续期分钟", 1, 120)
    backup = {"id": key, "kind": "backup", "status": "held", "actor": actor, "reference": reference,
              "allocation": [{"id": chosen["id"], "route": route["route"]} for route in routes],
              "fee_cents": fee, "expires": max(back_open + hold, minute + hold)}
    return {"changes": [backup], "response": backup}


def _handover(payload, records, actor, reference, minute):
    handover_minute = payload.get("handover_minute", minute)
    handover_minute = bounded_int(handover_minute, "实际还箱交接分钟", 0, 10**9)
    if handover_minute > minute:
        raise ValueError("实际还箱交接时间不能晚于登记时间")
    key = relay_key("handover", reference)
    old = _old(records, key, "handover")
    if old:
        return _replay(old)
    if handover_minute < RELAY["return_open_minute"]:
        raise ValueError("前站九点才开始还箱，交接时间早于还箱窗口")
    handling = bounded_int(RELAY["handling_minutes"], "转运加验衬分钟", 1, 120)
    record = {"id": key, "kind": "handover", "status": "returned", "actor": actor,
              "reference": reference, "handover_minute": handover_minute,
              "ready_minute": handover_minute + handling,
              "late": handover_minute + handling > RELAY["back_open_minute"]}
    return {"changes": [record], "response": record}


def _transfer(payload, records, actor, reference, minute):
    ready = _ready(records, reference)
    if ready is None:
        raise ValueError("前站还未还箱，不能转运")
    key = relay_key("transfer", reference)
    old = _old(records, key, "transfer")
    if old:
        return _replay(old)
    if minute < ready:
        raise ValueError("转运加验衬尚未满二十分钟，后站还不能接件")
    record = {"id": key, "kind": "transfer", "status": "in_transit", "actor": actor,
              "reference": reference, "ready_minute": ready, "arrived_minute": minute}
    return {"changes": [record], "response": record}


def _inspection(payload, records, actor, reference, minute):
    key = relay_key("inspection", reference)
    old = _old(records, key, "inspection")
    if old:
        return _replay(old)
    transfer = _old(records, relay_key("transfer", reference), "transfer")
    if transfer is None:
        raise ValueError("托衬尚未转运到后站，不能验衬")
    if minute < transfer["arrived_minute"]:
        raise ValueError("验衬时间不能早于到站时间")
    piece = payload.get("piece")
    piece = "OWN" if piece is None else bounded_text(piece, "托衬片号", 80)
    locked = {selection["id"] for row in records
              if row.get("kind") == "backup" and row.get("reference") == reference
              for selection in row.get("allocation", [])}
    if locked and piece not in locked and piece != "OWN":
        raise ValueError("验衬片号与所锁备衬不一致")
    record = {"id": key, "kind": "inspection", "status": "inspected", "actor": actor,
              "reference": reference, "pieces": [piece], "inspected_minute": minute}
    return {"changes": [record], "response": record}


def _receipt(payload, records, actor, reference, minute):
    key = relay_key("receipt", reference)
    old = _old(records, key, "receipt")
    if old:
        return _replay(old)
    inspection = _old(records, relay_key("inspection", reference), "inspection")
    if inspection is None:
        raise ValueError("后站尚未验好托衬，不能领用")
    if minute < inspection["inspected_minute"]:
        raise ValueError("领用时间不能早于验衬时间")
    record = {"id": key, "kind": "receipt", "status": "received", "actor": actor,
              "reference": reference, "pieces": inspection["pieces"],
              "received_minute": minute}
    return {"changes": [record], "response": record}


def apply(command, payload, records, policy, context):
    minute = effective_minute(payload, context)
    actor = bounded_text(context.get("actor", "demo-viewer"), "交接人")
    reference = bounded_text(payload.get("reference"), "交接流水")
    if command == "plan_relay":
        return plan(payload, records, policy, context)
    if command == "lock_backup":
        return _lock(payload, records, policy, context, actor, reference, minute)
    if command == "record_handover":
        return _handover(payload, records, actor, reference, minute)
    if command == "transfer_bundle":
        return _transfer(payload, records, actor, reference, minute)
    if command == "inspect_bundle":
        return _inspection(payload, records, actor, reference, minute)
    if command == "receive_bundle":
        return _receipt(payload, records, actor, reference, minute)
    raise ValueError("未知两站接用操作")
