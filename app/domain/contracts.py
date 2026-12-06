PROFILE = {
    "title": "榆梆偶戏团·巡演箱替换内衬寻配",
    "summary": "榆梆偶戏团巡演前按戏偶轮廓为三路运箱寻找现有托衬，签发可共用或分路领用的备件。",
    "direction": "多约束备件推荐",
    "object": "扁身纸偶巡演箱可替换托衬",
    "outcome": "跨路线可用托衬和带库存围栏的预约清单",
    "workflow": [
        "08:15 舞监记录江北巡演和临港巡演箱的长宽高及最大载重。",
        "08:30 工位核桃木、闭孔泡沫托衬分别称重并标价，库存按整片计算。",
        "09:00 按每条运线的可用材质、余量和带箱限重筛掉不可用型号。",
        "09:20 复核两路共用和分路采购选项，拒绝超出备件总额的组合。",
        "09:30 前站还箱未到时按两站交接时限决定是否锁一片备衬。",
        "10:00 库管暂锁主方案各型号的数量，给领用单标出过期时段。",
        "10:30 交付领用或释放未用库存，之后的新查配立即反映余量。",
    ],
}
RECORDS = [
    {"id": "YC-F1", "kind": "insert", "name": "薄身灰泡棉 B", "material": "foam",
     "footprint": [360, 270, 42], "cavity": [310, 230, 30], "weight_g": 250, "price_cents": 1400, "stock": 2},
    {"id": "YC-F2", "kind": "insert", "name": "短边粒棉 C", "material": "foam",
     "footprint": [335, 240, 39], "cavity": [278, 205, 26], "weight_g": 180, "price_cents": 1000, "stock": 2},
    {"id": "YC-C1", "kind": "insert", "name": "纸浆瓦楞坯", "material": "pulp",
     "footprint": [350, 260, 40], "cavity": [300, 220, 30], "weight_g": 290, "price_cents": 900, "stock": 1},
    {"id": "YC-W1", "kind": "insert", "name": "杉骨棉衬板", "material": "wood",
     "footprint": [365, 280, 44], "cavity": [308, 225, 31], "weight_g": 520, "price_cents": 2000, "stock": 1},
]
POLICY = {"min_margin_mm": 2, "hold_minutes": 25, "allowed_materials": ["foam", "pulp", "wood"],
          "alternates": 4}
OTHER_POLICY = {**POLICY, "allowed_materials": ["pulp", "wood"]}
COMMANDS = {"reserve_bundle": "暂锁多路线托衬主方案并出预约单",
            "issue_bundle": "将有效预约签发为领用单",
            "release_bundle": "释放本人的暂锁预约",
            "plan_relay": "按两站交接时限给出是否锁备衬的建议",
            "lock_backup": "九点半前锁定一片合用的备衬",
            "record_handover": "登记前站还箱交接，按实际交接时间衔接两站",
            "transfer_bundle": "前站还箱后转运托衬到后站",
            "inspect_bundle": "后站验衬，重试不重复添片",
            "receive_bundle": "后站验好托衬后领用"}
VIEWER_COMMANDS = ("plan_relay",)
# 两站接用同一片托衬：前站九点至九点五十还箱，转运加验衬二十分钟，后站十点开场。
# 九点半前八十元可锁一片备衬，过点让给别团。
RELAY = {"return_open_minute": 540, "return_close_minute": 590,
         "handling_minutes": 20, "back_open_minute": 600,
         "backup_fee_cents": 8000, "lock_deadline_minute": 570}
ROUTE_A = {"route": "port", "case_mm": [380, 290, 50], "puppet_mm": [305, 222, 24],
           "load_limit_g": 390, "material_options": ["foam", "pulp"]}
ROUTE_B = {"route": "river", "case_mm": [365, 275, 47], "puppet_mm": [264, 186, 18],
           "load_limit_g": 315, "material_options": ["foam"]}
DEMOS = [
    ({"routes": [ROUTE_A, ROUTE_B], "budget_cents": 3100}, "YC-F1+YC-F2"),
    ({"routes": [ROUTE_B], "budget_cents": 2200}, "YC-F2"),
    ({"routes": [ROUTE_A, ROUTE_B], "budget_cents": 1900}, None),
]
