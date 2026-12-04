# Enterprise ERP Domain Glossary & SQL Rules

This PostgreSQL database (`enterprise_erp`) has **44 tables across 6 schemas**. Always use **schema-qualified table names** (e.g., `hr.employees`, `payroll.paystubs`, `crm.clients`, `inventory.warehouse_stock`, `sales.orders`).

## Schemas Overview
- `org`: `companies`, `locations`, `departments`, `cost_centers`, `fiscal_periods`
- `hr`: `job_titles`, `employees`, `employee_addresses`, `employment_history`, `shifts`, `timesheets`, `time_off_requests`, `performance_reviews`
- `payroll`: `salary_structures`, `employee_compensation`, `benefit_plans`, `employee_benefits`, `payroll_runs`, `paystubs`, `tax_withholdings`
- `crm`: `client_tiers`, `clients`, `client_contacts`, `client_addresses`, `contracts`, `opportunities`, `support_tickets`
- `inventory`: `product_categories`, `suppliers`, `products`, `product_suppliers`, `warehouses`, `warehouse_stock`, `stock_movements`, `purchase_orders`, `purchase_order_items`
- `sales`: `promotions`, `orders`, `order_items`, `shipments`, `shipment_items`, `returns`, `invoices`, `payments`

## Key Business Rules & Formulas
- **Prevent Cartesian Fan-Out (CRITICAL):** When combining multiple fact/transactional tables (e.g., `payroll.paystubs`, `sales.orders`, `sales.order_items`, `sales.invoices`, `crm.support_tickets`, `hr.timesheets`) in a single query, ALWAYS pre-aggregate each fact table in its own separate CTE (`WITH dept_payroll AS (...), dept_sales AS (...)`) before joining on `department_id`, `employee_id`, or `client_id`. Never join two one-to-many fact tables in the same `SELECT`.
- **Active Employees:** `hr.employees.employment_status = 'Active'`
- **Available Stock:** `inventory.warehouse_stock.quantity_on_hand - inventory.warehouse_stock.quantity_reserved`
- **Low Stock Alert:** `inventory.warehouse_stock.quantity_on_hand < inventory.products.reorder_point`
- **Order Gross Margin:** `SUM(sales.order_items.line_total - (sales.order_items.quantity * sales.order_items.unit_cost))`
- **Outstanding Accounts Receivable (AR):** `sales.invoices.balance_due` where `status IN ('Overdue', 'Partially Paid', 'Sent')`
- **Payroll Cost:** `payroll.paystubs.gross_pay` (or `payroll.payroll_runs.total_gross_pay`)
- **Active Client ARR:** `SUM(crm.contracts.annual_recurring_value)` where `status = 'Active'`
