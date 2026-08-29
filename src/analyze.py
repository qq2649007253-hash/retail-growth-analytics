from __future__ import annotations

import argparse
import json
import sqlite3
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd


DATASET_URL = "https://cdn.uci-ics-mlr-prod.aws.uci.edu/352/online%2Bretail.zip"
DATASET_PAGE = "https://archive.ics.uci.edu/dataset/352/online+retail"


def parse_args() -> argparse.Namespace:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Build the UCI Online Retail business-analysis dataset and outputs."
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="Optional path to Online Retail.xlsx. Downloads the UCI source when omitted.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=project_root / "data" / "processed",
        help="Directory for CSV/JSON analysis outputs.",
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=project_root / "data" / "retail_analysis.db",
        help="SQLite database path used by the SQL portfolio queries.",
    )
    return parser.parse_args()


def ensure_source(project_root: Path, source: Path | None) -> Path:
    if source:
        source = source.resolve()
        if not source.exists():
            raise FileNotFoundError(f"Source file not found: {source}")
        return source

    raw_dir = project_root / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    workbook_path = raw_dir / "Online Retail.xlsx"
    if workbook_path.exists():
        return workbook_path

    zip_path = raw_dir / "online_retail.zip"
    print(f"Downloading UCI Online Retail dataset from {DATASET_URL}")
    urllib.request.urlretrieve(DATASET_URL, zip_path)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(raw_dir)
    if not workbook_path.exists():
        raise FileNotFoundError("Online Retail.xlsx was not found after extracting the archive.")
    return workbook_path


def load_and_prepare(
    source: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    raw = pd.read_excel(
        source,
        dtype={"InvoiceNo": "string", "StockCode": "string", "Country": "string"},
    )
    expected = {
        "InvoiceNo",
        "StockCode",
        "Description",
        "Quantity",
        "InvoiceDate",
        "UnitPrice",
        "CustomerID",
        "Country",
    }
    missing = expected - set(raw.columns)
    if missing:
        raise ValueError(f"Missing expected columns: {sorted(missing)}")

    data = raw.copy()
    data["InvoiceNo"] = data["InvoiceNo"].astype("string").str.strip()
    data["StockCode"] = data["StockCode"].astype("string").str.strip()
    data["Description"] = data["Description"].astype("string").str.strip()
    data["InvoiceDate"] = pd.to_datetime(data["InvoiceDate"], errors="coerce")
    data["Country"] = data["Country"].astype("string").str.strip()
    data["IsCancellation"] = data["InvoiceNo"].str.upper().str.startswith("C", na=False)
    data["LineRevenue"] = data["Quantity"] * data["UnitPrice"]
    data["InvoiceMonth"] = data["InvoiceDate"].dt.to_period("M").dt.to_timestamp()

    commercial = data.loc[
        data["Description"].notna()
        & data["InvoiceDate"].notna()
        & (data["UnitPrice"] > 0)
        & (data["Quantity"] != 0)
    ].copy()
    commercial["CustomerID"] = commercial["CustomerID"].astype("Int64").astype("string")

    sales = commercial.loc[(commercial["Quantity"] > 0) & ~commercial["IsCancellation"]].copy()
    returns = commercial.loc[(commercial["Quantity"] < 0) | commercial["IsCancellation"]].copy()
    customer_sales = sales.loc[sales["CustomerID"].notna()].copy()
    return raw, commercial, sales, returns, customer_sales


def build_data_quality(
    raw: pd.DataFrame,
    commercial: pd.DataFrame,
    sales: pd.DataFrame,
    customer_sales: pd.DataFrame,
) -> pd.DataFrame:
    total = len(raw)
    checks = [
        ("Raw rows", total, "Source row count"),
        ("Missing CustomerID", int(raw["CustomerID"].isna().sum()), "Excluded from customer-level analysis"),
        ("Missing description", int(raw["Description"].isna().sum()), "Excluded from merchandise analysis"),
        (
            "Cancellation rows",
            int(raw["InvoiceNo"].astype("string").str.upper().str.startswith("C", na=False).sum()),
            "Retained for net-revenue and return-rate calculations",
        ),
        ("Non-positive quantity", int((raw["Quantity"] <= 0).sum()), "Treated as cancellations/returns or invalid rows"),
        ("Non-positive unit price", int((raw["UnitPrice"] <= 0).sum()), "Excluded from revenue analysis"),
        ("Commercial valid rows", len(commercial), "Used for company-level sales, market, and product analysis"),
        ("Positive sales rows", len(sales), "Used for order and revenue analysis"),
        ("Identified positive sales rows", len(customer_sales), "Used for RFM, cohort, and repeat-purchase analysis"),
    ]
    quality = pd.DataFrame(checks, columns=["Metric", "Count", "Treatment"])
    quality["Rate"] = quality["Count"] / total
    return quality[["Metric", "Count", "Rate", "Treatment"]]


def build_summary(
    raw: pd.DataFrame,
    commercial: pd.DataFrame,
    sales: pd.DataFrame,
    returns: pd.DataFrame,
    customer_sales: pd.DataFrame,
) -> dict:
    gross_revenue = float(sales["LineRevenue"].sum())
    return_value = float(-returns["LineRevenue"].sum())
    net_revenue = float(commercial["LineRevenue"].sum())
    order_count = int(sales["InvoiceNo"].nunique())
    customer_count = int(customer_sales["CustomerID"].nunique())
    units_sold = int(sales["Quantity"].sum())
    customer_orders = customer_sales.groupby("CustomerID")["InvoiceNo"].nunique()
    repeat_customer_rate = float((customer_orders >= 2).mean())

    all_invoice_count = int(commercial["InvoiceNo"].nunique())
    cancellation_invoice_count = int(returns["InvoiceNo"].nunique())
    cancellation_order_rate = cancellation_invoice_count / all_invoice_count
    return_value_rate = return_value / gross_revenue

    return {
        "dataset_page": DATASET_PAGE,
        "source_rows": int(len(raw)),
        "commercial_rows": int(len(commercial)),
        "identified_rows": int(commercial["CustomerID"].notna().sum()),
        "positive_sales_rows": int(len(sales)),
        "identified_positive_sales_rows": int(len(customer_sales)),
        "date_start": commercial["InvoiceDate"].min().strftime("%Y-%m-%d"),
        "date_end": commercial["InvoiceDate"].max().strftime("%Y-%m-%d"),
        "gross_revenue": gross_revenue,
        "return_value": return_value,
        "net_revenue": net_revenue,
        "orders": order_count,
        "customers": customer_count,
        "units_sold": units_sold,
        "net_aov": net_revenue / order_count,
        "repeat_customer_rate": repeat_customer_rate,
        "return_value_rate": return_value_rate,
        "cancellation_order_rate": cancellation_order_rate,
    }


def build_monthly(
    commercial: pd.DataFrame,
    sales: pd.DataFrame,
    customer_sales: pd.DataFrame,
) -> pd.DataFrame:
    sales_orders = sales.groupby("InvoiceMonth").agg(
        GrossRevenue=("LineRevenue", "sum"),
        Orders=("InvoiceNo", "nunique"),
        Units=("Quantity", "sum"),
    )
    customers = customer_sales.groupby("InvoiceMonth").agg(Customers=("CustomerID", "nunique"))
    net = commercial.groupby("InvoiceMonth").agg(NetRevenue=("LineRevenue", "sum"))
    returns = (
        commercial.loc[commercial["Quantity"] < 0]
        .groupby("InvoiceMonth")["LineRevenue"]
        .sum()
        .abs()
        .rename("ReturnValue")
    )
    monthly = (
        sales_orders.join(customers, how="left")
        .join(net, how="outer")
        .join(returns, how="left")
        .fillna(0)
        .reset_index()
    )
    monthly["NetAOV"] = monthly["NetRevenue"] / monthly["Orders"]
    monthly["ReturnRate"] = monthly["ReturnValue"] / monthly["GrossRevenue"]
    monthly["RevenueMoM"] = monthly["NetRevenue"].pct_change()

    first_month = customer_sales.groupby("CustomerID")["InvoiceMonth"].min().rename("FirstPurchaseMonth")
    monthly_customers = customer_sales[["CustomerID", "InvoiceMonth"]].drop_duplicates().merge(
        first_month, on="CustomerID", how="left"
    )
    monthly_repeat = (
        monthly_customers.assign(
            IsReturning=lambda frame: frame["FirstPurchaseMonth"] < frame["InvoiceMonth"]
        )
        .groupby("InvoiceMonth")["IsReturning"]
        .mean()
        .rename("MonthlyReturningCustomerRate")
    )
    monthly = monthly.merge(monthly_repeat, on="InvoiceMonth", how="left")
    max_date = commercial["InvoiceDate"].max()
    monthly["IsCompleteMonth"] = monthly["InvoiceMonth"] < max_date.to_period("M").to_timestamp()
    return monthly.sort_values("InvoiceMonth")


def build_country(commercial: pd.DataFrame, sales: pd.DataFrame) -> pd.DataFrame:
    country_net = commercial.groupby("Country").agg(NetRevenue=("LineRevenue", "sum"))
    country_sales = sales.groupby("Country").agg(
        GrossRevenue=("LineRevenue", "sum"),
        Orders=("InvoiceNo", "nunique"),
        Customers=("CustomerID", "nunique"),
        Units=("Quantity", "sum"),
    )
    country = country_sales.join(country_net, how="left").reset_index()
    country["NetAOV"] = country["NetRevenue"] / country["Orders"]
    country["RevenueShare"] = country["NetRevenue"] / country["NetRevenue"].sum()
    return country.sort_values("NetRevenue", ascending=False)


def build_product(commercial: pd.DataFrame, sales: pd.DataFrame) -> pd.DataFrame:
    non_merchandise = {
        "POST",
        "DOT",
        "M",
        "BANK CHARGES",
        "AMAZONFEE",
        "CRUK",
        "S",
        "PADS",
    }
    product_commercial = commercial.loc[~commercial["StockCode"].isin(non_merchandise)].copy()
    product_sales = sales.loc[~sales["StockCode"].isin(non_merchandise)].copy()

    product_net = product_commercial.groupby(["StockCode", "Description"]).agg(
        NetRevenue=("LineRevenue", "sum")
    )
    product_gross = product_sales.groupby(["StockCode", "Description"]).agg(
        GrossRevenue=("LineRevenue", "sum"),
        Units=("Quantity", "sum"),
        Orders=("InvoiceNo", "nunique"),
        Customers=("CustomerID", "nunique"),
    )
    products = product_gross.join(product_net, how="left").reset_index()
    products["AverageSellingPrice"] = products["GrossRevenue"] / products["Units"]
    products["RevenueShare"] = products["NetRevenue"] / products["NetRevenue"].sum()
    return products.sort_values("NetRevenue", ascending=False)


def assign_segment(row: pd.Series) -> str:
    r, f, m = row["RScore"], row["FScore"], row["MScore"]
    if r >= 4 and f >= 4 and m >= 4:
        return "Champions"
    if f >= 4 and m >= 3:
        return "Loyal Customers"
    if r >= 4 and 2 <= f <= 3:
        return "Potential Loyalists"
    if r >= 4 and f == 1:
        return "New Customers"
    if r <= 2 and f >= 3:
        return "At Risk"
    if r <= 2 and f <= 2:
        return "Hibernating"
    return "Needs Attention"


def build_rfm(sales: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    snapshot_date = sales["InvoiceDate"].max().normalize() + pd.Timedelta(days=1)
    rfm = sales.groupby("CustomerID").agg(
        LastPurchase=("InvoiceDate", "max"),
        Frequency=("InvoiceNo", "nunique"),
        Monetary=("LineRevenue", "sum"),
    )
    rfm["Recency"] = (snapshot_date - rfm["LastPurchase"].dt.normalize()).dt.days
    rfm["RScore"] = pd.qcut(
        rfm["Recency"].rank(method="first"), 5, labels=[5, 4, 3, 2, 1]
    ).astype(int)
    rfm["FScore"] = pd.qcut(
        rfm["Frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]
    ).astype(int)
    rfm["MScore"] = pd.qcut(
        rfm["Monetary"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]
    ).astype(int)
    rfm["RFMScore"] = (
        rfm["RScore"].astype(str) + rfm["FScore"].astype(str) + rfm["MScore"].astype(str)
    )
    rfm["Segment"] = rfm.apply(assign_segment, axis=1)
    rfm = rfm.reset_index()

    segment = rfm.groupby("Segment").agg(
        Customers=("CustomerID", "nunique"),
        Revenue=("Monetary", "sum"),
        AvgRecencyDays=("Recency", "mean"),
        AvgOrders=("Frequency", "mean"),
        AvgCustomerValue=("Monetary", "mean"),
    )
    segment["CustomerShare"] = segment["Customers"] / segment["Customers"].sum()
    segment["RevenueShare"] = segment["Revenue"] / segment["Revenue"].sum()
    segment = segment.reset_index().sort_values("Revenue", ascending=False)
    return rfm, segment


def build_cohort(sales: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    customer_first = sales.groupby("CustomerID")["InvoiceMonth"].min().rename("CohortMonth")
    activity = sales[["CustomerID", "InvoiceMonth"]].drop_duplicates().merge(
        customer_first, on="CustomerID", how="left"
    )
    activity["CohortIndex"] = (
        (activity["InvoiceMonth"].dt.year - activity["CohortMonth"].dt.year) * 12
        + activity["InvoiceMonth"].dt.month
        - activity["CohortMonth"].dt.month
    )
    counts = activity.pivot_table(
        index="CohortMonth",
        columns="CohortIndex",
        values="CustomerID",
        aggfunc="nunique",
    ).sort_index()
    retention = counts.divide(counts[0], axis=0)
    counts = counts.reset_index()
    retention = retention.reset_index()
    return counts, retention


def make_json_safe(value):
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return pd.Timestamp(value).strftime("%Y-%m-%d")
    if pd.isna(value):
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def dataframe_records(frame: pd.DataFrame) -> list[dict]:
    return [
        {str(key): make_json_safe(value) for key, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def write_outputs(
    output_dir: Path,
    sales: pd.DataFrame,
    summary: dict,
    quality: pd.DataFrame,
    monthly: pd.DataFrame,
    country: pd.DataFrame,
    products: pd.DataFrame,
    rfm: pd.DataFrame,
    segment: pd.DataFrame,
    cohort_counts: pd.DataFrame,
    cohort_retention: pd.DataFrame,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    exports = {
        "data_quality.csv": quality,
        "monthly_kpis.csv": monthly,
        "country_kpis.csv": country,
        "top_products.csv": products.head(100),
        "rfm_customers.csv": rfm,
        "rfm_segments.csv": segment,
        "cohort_counts.csv": cohort_counts,
        "cohort_retention.csv": cohort_retention,
    }
    for name, frame in exports.items():
        frame.to_csv(output_dir / name, index=False, encoding="utf-8-sig")

    sample_columns = [
        "InvoiceNo",
        "StockCode",
        "Description",
        "Quantity",
        "InvoiceDate",
        "UnitPrice",
        "CustomerID",
        "Country",
        "LineRevenue",
    ]
    sales[sample_columns].head(3000).to_csv(
        output_dir / "clean_transactions_sample.csv", index=False, encoding="utf-8-sig"
    )
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    workbook_data = {
        "summary": summary,
        "quality": dataframe_records(quality),
        "monthly": dataframe_records(monthly),
        "country": dataframe_records(country.head(20)),
        "products": dataframe_records(products.head(20)),
        "rfm_segments": dataframe_records(segment),
        "cohort_counts": dataframe_records(cohort_counts),
        "cohort_retention": dataframe_records(cohort_retention),
        "sample": dataframe_records(sales[sample_columns].head(500)),
    }
    (output_dir / "workbook_data.json").write_text(
        json.dumps(workbook_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def write_database(database: Path, commercial: pd.DataFrame) -> None:
    database.parent.mkdir(parents=True, exist_ok=True)
    if database.exists():
        database.unlink()

    columns = [
        "InvoiceNo",
        "StockCode",
        "Description",
        "Quantity",
        "InvoiceDate",
        "UnitPrice",
        "CustomerID",
        "Country",
        "LineRevenue",
        "InvoiceMonth",
        "IsCancellation",
    ]
    sql_data = commercial[columns].copy()
    sql_data["InvoiceDate"] = sql_data["InvoiceDate"].dt.strftime("%Y-%m-%d %H:%M:%S")
    sql_data["InvoiceMonth"] = sql_data["InvoiceMonth"].dt.strftime("%Y-%m-01")
    sql_data["IsCancellation"] = sql_data["IsCancellation"].astype(int)
    sql_data.columns = [
        "invoice_no",
        "stock_code",
        "description",
        "quantity",
        "invoice_date",
        "unit_price",
        "customer_id",
        "country",
        "line_revenue",
        "invoice_month",
        "is_cancellation",
    ]

    with sqlite3.connect(database) as connection:
        sql_data.to_sql("transactions", connection, index=False, chunksize=20_000)
        connection.executescript(
            """
            CREATE INDEX idx_transactions_invoice ON transactions(invoice_no);
            CREATE INDEX idx_transactions_customer ON transactions(customer_id);
            CREATE INDEX idx_transactions_month ON transactions(invoice_month);
            CREATE INDEX idx_transactions_country ON transactions(country);
            CREATE INDEX idx_transactions_product ON transactions(stock_code);
            """
        )


def main() -> None:
    args = parse_args()
    project_root = Path(__file__).resolve().parents[1]
    source = ensure_source(project_root, args.source)
    print(f"Reading {source}")
    raw, commercial, sales, returns, customer_sales = load_and_prepare(source)

    summary = build_summary(raw, commercial, sales, returns, customer_sales)
    quality = build_data_quality(raw, commercial, sales, customer_sales)
    monthly = build_monthly(commercial, sales, customer_sales)
    country = build_country(commercial, sales)
    products = build_product(commercial, sales)
    rfm, segment = build_rfm(customer_sales)
    cohort_counts, cohort_retention = build_cohort(customer_sales)

    write_outputs(
        args.output_dir,
        customer_sales,
        summary,
        quality,
        monthly,
        country,
        products,
        rfm,
        segment,
        cohort_counts,
        cohort_retention,
    )
    write_database(args.database, commercial)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Processed outputs: {args.output_dir}")
    print(f"SQLite database: {args.database}")


if __name__ == "__main__":
    main()
