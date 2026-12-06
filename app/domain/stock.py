from collections import Counter


def bounded_text(value, label, limit=70):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{label}须为 1–{limit} 字")
    return value.strip()


def bounded_int(value, label, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{label}须在 {lower}–{upper} 之间")
    return value


def effective_minute(query, context):
    return bounded_int(query.get("minute", context.get("minute") or 0), "操作分钟", 0, 10**9)


def hold_active(hold, minute):
    if hold.get("kind") not in ("reservation", "backup"):
        return False
    return hold["status"] == "issued" or hold["status"] == "held" and hold["expires"] > minute


def _occupied(hold):
    # 两站接用的备衬只占一片，按片号去重，不因两站各记一次而扣两片。
    if hold.get("kind") == "backup":
        return {selection["id"] for selection in hold["allocation"]}
    return [selection["id"] for selection in hold["allocation"]]


def available_stock(records, minute):
    quantity = Counter({row["id"]: row["stock"] for row in records if row.get("kind") == "insert"})
    for hold in records:
        if hold_active(hold, minute):
            quantity.subtract(_occupied(hold))
    return quantity
