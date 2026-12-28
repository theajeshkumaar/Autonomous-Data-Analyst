-- Step 1 uses its own query so analysis.sql can keep the product comparison.
SELECT COUNT(*) AS completed_orders,
       COALESCE(SUM(quantity * unit_price), 0) AS revenue_inr
FROM sales
WHERE status = 'Completed';
