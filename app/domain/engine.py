from collections import Counter
from itertools import product

from .stock import available_stock, bounded_int, bounded_text, effective_minute


def _triple(value, label):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{label}需按长宽高填写三个毫米值")
    return [bounded_int(dimension, label, 1, 2000) for dimension in value]


def _route(raw):
    if not isinstance(raw, dict):
        raise ValueError("路线须为对象")
    materials = raw.get("material_options")
    if not isinstance(materials, list) or not 1 <= len(materials) <= 8:
        raise ValueError("每个路线须申报 1–8 个允许材质")
    return {
        "route": bounded_text(raw.get("route"), "运线"),
        "case": _triple(raw.get("case_mm"), "箱内净尺寸"),
        "puppet": _triple(raw.get("puppet_mm"), "戏偶外轮廓"),
        "limit": bounded_int(raw.get("load_limit_g"), "内衬限重克数", 1, 10000),
        "materials": {bounded_text(value, "允许材质") for value in materials},
    }


def _options(route, available, allowed_materials, margin):
    result = []
    for item in available:
        if item["material"] not in route["materials"] & allowed_materials or item["weight_g"] > route["limit"]:
            continue
        for flipped in (False, True):
            if flipped:
                footprint = [item["footprint"][1], item["footprint"][0], item["footprint"][2]]
                cavity = [item["cavity"][1], item["cavity"][0], item["cavity"][2]]
            else:
                footprint, cavity = item["footprint"], item["cavity"]
            clearance = [outer - inner for outer, inner in zip(cavity, route["puppet"])]
            if min(clearance) < margin or any(a > b for a, b in zip(footprint, route["case"])):
                continue
            result.append({"id": item["id"], "route": route["route"], "material": item["material"],
                           "weight_g": item["weight_g"], "price_cents": item["price_cents"],
                           "clearance_mm": clearance, "rotated": flipped})
            break
    return result


def evaluate(query, records, policy, context):
    minute = effective_minute(query, context)
    routes = query.get("routes")
    if not isinstance(routes, list) or not 1 <= len(routes) <= 3:
        raise ValueError("同一备件单须包含 1–3 条同程路线")
    routes = sorted((_route(route) for route in routes), key=lambda route: route["route"])
    if len({route["route"] for route in routes}) != len(routes):
        raise ValueError("运线代号不可重复")
    budget = bounded_int(query.get("budget_cents"), "可用预算分", 1, 10**7)
    margin = bounded_int(policy["min_margin_mm"], "安全余量毫米", 0, 50)
    take = bounded_int(policy["alternates"], "方案数", 1, 8)
    stock = available_stock(records, minute)
    available = [row for row in records if row.get("kind") == "insert" and stock[row["id"]] > 0]
    allowed = set(policy["allowed_materials"])
    supports = [_options(route, available, allowed, margin) for route in routes]
    if any(len(group) > 45 for group in supports):
        raise ValueError("符合来源过多，请细化材质或承重，单运线最多参与 45 个型号")
    proposals = []
    for allocation in product(*supports):
        required = Counter(options["id"] for options in allocation)
        cents = sum(options["price_cents"] for options in allocation)
        if cents > budget or any(count > stock[record_id] for record_id, count in required.items()):
            continue
        weight = sum(options["weight_g"] for options in allocation)
        identifier = "+".join(options["id"] for options in allocation)
        proposals.append(((cents, len(required), weight, identifier), {
            "id": identifier, "allocation": list(allocation),
            "total_price_cents": cents, "total_weight_g": weight, "shared_model": len(required) == 1,
        }))
    uncovered = [route["route"] for route, choices in zip(routes, supports) if not choices]
    return {"items": [item for _, item in sorted(proposals, key=lambda pair: pair[0])[:take]],
            "unmatched_routes": uncovered, "budget_cents": budget, "minute": minute}
