# 电商零售经营分析：销售趋势、客户分层与复购洞察

![Excel经营看板](dashboard/dashboard_preview.png)

这是一个面向初级数据分析岗位的完整业务分析项目。项目使用 UCI Online Retail 真实交易数据，通过 **SQLite SQL + Python Pandas + Excel** 完成数据清洗、经营指标分析、RFM客户分层、同期群留存分析和可视化经营看板。

> 数据包含 541,909 条交易明细，覆盖 2010-12-01 至 2011-12-09。原始数据最后一个月份不完整，因此月度趋势和留存结论只把 2011-11 及以前月份作为完整月份比较。

## 一、业务问题

本项目主要回答以下问题：

1. 销售额、订单量和客单价如何随月份变化？
2. 退货/取消订单对净销售额造成多大影响？
3. 哪些国家市场和商品贡献主要销售额？
4. 整体复购情况如何，哪些客户值得优先运营？
5. 不同首购月份的客户，在后续月份的留存表现如何？

## 二、分析结论

| 指标 | 结果 | 口径 |
| --- | ---: | --- |
| 净销售额 | £9,769,872 | 有效经营交易销售额扣除退货/取消金额 |
| 毛销售额 | £10,666,685 | 正向销售金额，不扣退货 |
| 正向订单数 | 19,960 | 正数量且非取消发票的去重订单数 |
| 可识别购买客户 | 4,338 | CustomerID非空且至少购买1次 |
| 净客单价 | £489.47 | 净销售额 / 正向订单数 |
| 复购客户率 | 65.6% | 购买不少于2次的客户 / 购买客户 |
| 退货金额率 | 8.4% | 退货/取消金额 / 毛销售额 |
| 取消订单率 | 16.1% | 取消发票数 / 全部有效发票数 |

主要发现：

- 完整月份销售高点出现在 **2011-11**，净销售额约 £1.46M，体现明显的年末旺季特征。
- 英国贡献约 **84.0%** 的净销售额，国际市场中荷兰、爱尔兰和德国领先，整体存在较高的单一市场集中度。
- “冠军客户”占客户数约 **21.8%**，却贡献约 **64.6%** 的可识别客户消费金额，应作为会员维护和流失预警的最高优先级。
- 整体复购客户率为 **65.6%**；不同首购同期群的次月留存存在明显差异，可以继续结合渠道、商品和活动数据定位原因。
- 退货金额率为 **8.4%**，后续可进一步分析高退货商品、客户和月份，区分质量问题、批发撤单和异常交易。

## 三、关键分析口径

项目把数据拆为两种口径，避免因为缺失 CustomerID 而错误删除经营收入：

- **经营口径**：商品、日期、价格和数量有效即可；即使 CustomerID 缺失，仍用于公司销售额、国家市场和商品贡献分析。
- **客户口径**：在经营口径基础上要求 CustomerID 非空；用于复购率、RFM和同期群留存分析。

主要清洗规则：

- InvoiceNo 以 `C` 开头或 Quantity 为负数：识别为取消/退货，保留用于净销售额和退货率计算。
- UnitPrice 小于等于0：不计入经营分析。
- Description 缺失：不计入商品和经营分析。
- CustomerID 缺失：保留在经营分析，排除出客户分析。
- 2011-12：标记为不完整月份，不直接与完整月份比较。

## 四、技术实现

### SQL

[`sql/business_analysis.sql`](sql/business_analysis.sql) 包含8组可运行查询，使用：

- CTE与条件聚合构建核心KPI；
- `LAG` 计算月度销售额环比；
- `NTILE` 构建SQL版RFM五分位评分；
- 日期函数实现首购同期群和留存率；
- `CASE WHEN`、`NULLIF`、窗口聚合完成退货率及市场贡献分析。

SQL运行结果预览见 [`data/processed/sql_results.md`](data/processed/sql_results.md)。

### Pandas

[`src/analyze.py`](src/analyze.py) 完成：

- 公开数据自动下载、类型标准化和质量检查；
- 毛销售额、净销售额、退货率、复购率等经营指标；
- `groupby`、`pivot_table`、`qcut` 完成月度分析、同期群留存与RFM分层；
- 生成SQLite数据库、CSV结果及Excel所需数据。

### Excel

[`dashboard/retail_business_dashboard.xlsx`](dashboard/retail_business_dashboard.xlsx) 包含：

- 公式引用的KPI卡片；
- 月度销售趋势、国际市场、客户分层和商品贡献图表；
- 同期群留存热力图；
- 数据质量、指标口径、数据样例和来源说明；
- 10个工作表，便于面试时逐层解释分析过程。

## 五、项目结构

```text
retail_growth_analytics/
├─ README.md
├─ requirements.txt
├─ src/
│  ├─ analyze.py
│  └─ run_sql_queries.py
├─ sql/
│  └─ business_analysis.sql
├─ dashboard/
│  ├─ retail_business_dashboard.xlsx
│  └─ dashboard_preview.png
├─ data/
│  ├─ README.md
│  └─ processed/
└─ docs/
   ├─ analysis_report.md
   ├─ interview_guide.md
   └─ resume_bullets.md
```

## 六、本地运行

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python src/analyze.py
python src/run_sql_queries.py
```

`analyze.py` 会自动从UCI下载原始数据，并在本地生成 `data/retail_analysis.db`。原始数据和SQLite数据库已加入 `.gitignore`，不会提交到GitHub。

## 七、数据来源与限制

- 数据集：[UCI Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail)
- DOI：[10.24432/C5BW33](https://doi.org/10.24432/C5BW33)
- 许可：CC BY 4.0

数据没有商品成本、营销渠道、广告费用和网站访问行为，因此本项目不能计算利润、获客成本或浏览到购买转化率。RFM和同期群结果用于描述客户行为，不代表营销动作与复购之间存在因果关系。

## 八、使用说明

如果将本项目写入简历，应先亲自运行代码、检查Excel，并确保能够独立解释数据清洗、SQL查询、RFM、同期群留存和业务建议。可直接参考 [`docs/resume_bullets.md`](docs/resume_bullets.md) 与 [`docs/interview_guide.md`](docs/interview_guide.md)。
