WITH product_sales AS (
    SELECT
        product,

        SUM(CASE
            WHEN strftime('%Y-%m', order_date) = '2026-10'
            THEN quantity * unit_price
            ELSE 0
        END) AS october_revenue,

        SUM(CASE
            WHEN strftime('%Y-%m', order_date) = '2026-11'
            THEN quantity * unit_price
            ELSE 0
        END) AS november_revenue

    FROM sales
    WHERE status = 'Completed'
    AND category = 'Electronics'
    GROUP BY product
)
SELECT
    product,
    october_revenue,
    november_revenue,

    november_revenue - october_revenue
    AS revenue_change,

    ROUND(
        (november_revenue - october_revenue)
        * 100.0 / NULLIF(october_revenue, 0),
        2
    ) AS percentage_change,

    CASE
        WHEN november_revenue > october_revenue
            THEN 'Growing'
        WHEN november_revenue < october_revenue
            THEN 'Declining'
        ELSE 'Stable'
    END AS trend

FROM product_sales
ORDER BY revenue_change;
