# 数据目录

原始数据来自 UCI Machine Learning Repository 的 **Online Retail** 数据集：

- 数据页：https://archive.ics.uci.edu/dataset/352/online+retail
- DOI：https://doi.org/10.24432/C5BW33
- 许可：CC BY 4.0
- 规模：541,909 条交易明细，时间范围为 2010-12-01 至 2011-12-09

运行 `python src/analyze.py` 时，程序会自动下载原始压缩包到 `data/raw/`。原始文件和本地 SQLite 数据库已加入 `.gitignore`，不会提交到 GitHub。

`processed/` 保存可直接检查的汇总结果、500行Excel样例数据及分析输出。
