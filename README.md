# 榆梆偶戏团·巡演箱替换内衬寻配

榆梆偶戏团巡演前按戏偶轮廓为三路运箱寻找现有托衬，签发可共用或分路领用的备件。

## 本地运行

运行环境为 Python 3.11.2。只使用标准库，SQLite 以 WAL 模式保存状态。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app deltas --limit 4
python3 -m app --actor demo-viewer --role viewer search examples/query.json
python3 -m app --actor demo-viewer --role viewer search examples/dirty-query.json
python3 -m app operate examples/operation.json --key sample-operation
python3 -m unittest
```

正常样例首条结果为 `YC-F1+YC-F2`。异常样例命令报告结构化输入错误。

## 业务流程

- 08:15 舞监记录江北巡演和临港巡演箱的长宽高及最大载重。
- 08:30 工位核桃木、闭孔泡沫托衬分别称重并标价，库存按整片计算。
- 09:00 按每条运线的可用材质、余量和带箱限重筛掉不可用型号。
- 09:20 复核两路共用和分路采购选项，拒绝超出备件总额的组合。
- 10:00 库管暂锁主方案各型号的数量，给领用单标出过期时段。
- 10:30 交付领用或释放未用库存，之后的新查配立即反映余量。

## HTTP 服务

设置三个不同的 CATALOG_*_TOKEN 后运行 `python3 -m app serve --seed`。使用 Docker 时，也可运行 `docker compose up --build`。默认绑定同机的 8000 端口。

可用接口见 [HTTP 字段](docs/http.md)，上线与回滚规则见 [变更发布](docs/releases.md)。
