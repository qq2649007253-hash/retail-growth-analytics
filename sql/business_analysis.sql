-- UCI Online Retail business analysis
-- SQLite 3.x; source table: transactions

-- QUERY: 01_kpi_overview
WITH order_flags AS (
    SELECT
        invoice_no,
        MAX(CASE WHEN is_cancellation = 1 OR quantity < 0 THEN 1 ELSE 0 END) AS is_cancelled
    FROM transactions
    GROUP BY invoice_no
),
customer_orders AS (
    SELECT customer_id, COUNT(DISTINCT invoice_no) AS order_count
    FROM transactions
    WHERE quantity > 0 AND is_cancellation = 0 AND customer_id IS NOT NULL
    GROUP BY customer_id
),
base_kpis AS (
    SELECT
        SUM(CASE WHEN quantity > 0 AND is_cancellation = 0 THEN line_revenue ELSE 0 END) AS gross_revenue,
        SUM(line_revenue) AS net_revenue,
        COUNT(DISTINCT CASE WHEN quantity > 0 AND is_cancellation = 0 THEN invoice_no END) AS orders,
        COUNT(DISTINCT CASE WHEN quantity > 0 AND is_cancellation = 0 THEN customer_id END) AS customers
    FROM transactions
),
repeat_kpi AS (
    SELECT AVG(CASE WHEN order_count >= 2 THEN 1.0 ELSE 0 END) AS repeat_customer_rate
    FROM customer_orders
),
cancellation_kpi AS (
    SELECT AVG(is_cancelled * 1.0) AS cancellation_order_rate
    FROM order_flags
)
SELECT
    ROUND(b.gross_revenue, 2) AS gross_revenue,
    ROUND(b.net_revenue, 2) AS net_revenue,
    b.orders,
    b.customers,
    ROUND(b.net_revenue / NULLIF(b.orders, 0), 2) AS net_aov,
    ROUND(r.repeat_customer_rate * 100, 2) AS repeat_customer_rate_pct,
    ROUND(c.cancellation_order_rate * 100, 2) AS cancellation_order_rate_pct
FROM base_kpis AS b
CROSS JOIN repeat_kpi AS r
CROSS JOIN cancellation_kpi AS c;

-- QUERY: 02_monthly_growth
WITH monthly AS (
    SELECT
        invoice_month,
        SUM(line_revenue) AS net_revenue,
        COUNT(DISTINCT CASE WHEN quantity > 0 AND is_cancellation = 0 THEN invoice_no END) AS orders,
        COUNT(DISTINCT CASE WHEN quantity > 0 AND is_cancellation = 0 THEN customer_id END) AS customers
    FROM transactions
    GROUP BY invoice_month
),
with_previous AS (
    SELECT
        *,
        LAG(net_revenue) OVER (ORDER BY invoice_month) AS previous_revenue
    FROM monthly
)
SELECT
    invoice_month,
    ROUND(net_revenue, 2) AS net_revenue,
    orders,
    customers,
    ROUND(net_revenue / NULLIF(orders, 0), 2) AS net_aov,
    ROUND((net_revenue / NULLIF(previous_revenue, 0) - 1) * 100, 2) AS revenue_mom_pct
FROM with_previous
ORDER BY invoice_month;

-- QUERY: 03_country_contribution
SELECT
    country,
    ROUND(SUM(line_revenue), 2) AS net_revenue,
    COUNT(DISTINCT CASE WHEN quantity > 0 AND is_cancellation = 0 THEN invoice_no END) AS orders,
    COUNT(DISTINCT CASE WHEN quantity > 0 AND is_cancellation = 0 THEN customer_id END) AS customers,
    ROUND(
        SUM(line_revenue) * 100.0 / SUM(SUM(line_revenue)) OVER (),
        2
    ) AS revenue_share_pct
FROM transactions
GROUP BY country
HAVING SUM(line_revenue) > 0
ORDER BY net_revenue DESC
LIMIT 15;

-- QUERY: 04_top_products
SELECT
    stock_code,
    description,
    ROUND(SUM(line_revenue), 2) AS net_revenue,
    SUM(quantity) AS net_units,
    COUNT(DISTINCT CASE WHEN quantity > 0 AND is_cancellation = 0 THEN invoice_no END) AS orders
FROM transactions
WHERE stock_code NOT IN ('POST', 'DOT', 'M', 'BANK CHARGES', 'AMAZONFEE', 'CRUK', 'S', 'PADS')
GROUP BY stock_code, description
HAVING SUM(line_revenue) > 0
ORDER BY net_revenue DESC
LIMIT 20;

-- QUERY: 05_repeat_purchase
WITH customer_orders AS (
    SELECT
        customer_id,
        COUNT(DISTINCT invoice_no) AS orders,
        SUM(line_revenue) AS gross_purchase_value,
        MIN(invoice_date) AS first_purchase,
        MAX(invoice_date) AS last_purchase
    FROM transactions
    WHERE quantity > 0 AND is_cancellation = 0 AND customer_id IS NOT NULL
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS customers,
    SUM(CASE WHEN orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    ROUND(AVG(CASE WHEN orders >= 2 THEN 1.0 ELSE 0 END) * 100, 2) AS repeat_customer_rate_pct,
    ROUND(AVG(orders), 2) AS avg_orders_per_customer,
    ROUND(AVG(gross_purchase_value), 2) AS avg_customer_value
FROM customer_orders;

-- QUERY: 06_rfm_customer_segments
WITH customer_value AS (
    SELECT
        customer_id,
        CAST(julianday('2011-12-10') - julianday(MAX(invoice_date)) AS INTEGER) AS recency_days,
        COUNT(DISTINCT invoice_no) AS frequency,
        SUM(line_revenue) AS monetary
    FROM transactions
    WHERE quantity > 0 AND is_cancellation = 0 AND customer_id IS NOT NULL
    GROUP BY customer_id
),
rfm AS (
    SELECT
        *,
        6 - NTILE(5) OVER (ORDER BY recency_days) AS r_score,
        NTILE(5) OVER (ORDER BY frequency) AS f_score,
        NTILE(5) OVER (ORDER BY monetary) AS m_score
    FROM customer_value
),
segmented AS (
    SELECT
        *,
        CASE
            WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
            WHEN f_score >= 4 AND m_score >= 3 THEN 'Loyal Customers'
            WHEN r_score >= 4 AND f_score BETWEEN 2 AND 3 THEN 'Potential Loyalists'
            WHEN r_score >= 4 AND f_score = 1 THEN 'New Customers'
            WHEN r_score <= 2 AND f_score >= 3 THEN 'At Risk'
            WHEN r_score <= 2 AND f_score <= 2 THEN 'Hibernating'
            ELSE 'Needs Attention'
        END AS segment
    FROM rfm
)
SELECT
    segment,
    COUNT(*) AS customers,
    ROUND(SUM(monetary), 2) AS revenue,
    ROUND(AVG(recency_days), 1) AS avg_recency_days,
    ROUND(AVG(frequency), 1) AS avg_orders
FROM segmented
GROUP BY segment
ORDER BY revenue DESC;

-- QUERY: 07_cohort_retention_long_form
WITH positive_orders AS (
    SELECT DISTINCT
        customer_id,
        invoice_no,
        invoice_month
    FROM transactions
    WHERE quantity > 0 AND is_cancellation = 0 AND customer_id IS NOT NULL
),
first_purchase AS (
    SELECT customer_id, MIN(invoice_month) AS cohort_month
    FROM positive_orders
    GROUP BY customer_id
),
activity AS (
    SELECT
        p.customer_id,
        f.cohort_month,
        p.invoice_month,
        (
            (CAST(strftime('%Y', p.invoice_month) AS INTEGER) - CAST(strftime('%Y', f.cohort_month) AS INTEGER)) * 12
            + CAST(strftime('%m', p.invoice_month) AS INTEGER)
            - CAST(strftime('%m', f.cohort_month) AS INTEGER)
        ) AS cohort_index
    FROM positive_orders AS p
    JOIN first_purchase AS f USING (customer_id)
),
cohort_activity AS (
    SELECT cohort_month, cohort_index, COUNT(DISTINCT customer_id) AS active_customers
    FROM activity
    GROUP BY cohort_month, cohort_index
),
cohort_size AS (
    SELECT cohort_month, active_customers AS cohort_customers
    FROM cohort_activity
    WHERE cohort_index = 0
)
SELECT
    a.cohort_month,
    a.cohort_index,
    s.cohort_customers,
    a.active_customers,
    ROUND(a.active_customers * 100.0 / s.cohort_customers, 2) AS retention_rate_pct
FROM cohort_activity AS a
JOIN cohort_size AS s USING (cohort_month)
ORDER BY a.cohort_month, a.cohort_index;

-- QUERY: 08_return_rate_by_month
SELECT
    invoice_month,
    ROUND(SUM(CASE WHEN quantity > 0 AND is_cancellation = 0 THEN line_revenue ELSE 0 END), 2) AS gross_revenue,
    ROUND(-SUM(CASE WHEN quantity < 0 OR is_cancellation = 1 THEN line_revenue ELSE 0 END), 2) AS return_value,
    ROUND(SUM(line_revenue), 2) AS net_revenue,
    ROUND(
        -SUM(CASE WHEN quantity < 0 OR is_cancellation = 1 THEN line_revenue ELSE 0 END) * 100.0 /
        NULLIF(SUM(CASE WHEN quantity > 0 AND is_cancellation = 0 THEN line_revenue ELSE 0 END), 0),
        2
    ) AS return_value_rate_pct
FROM transactions
GROUP BY invoice_month
ORDER BY invoice_month;
