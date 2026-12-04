-- Enterprise ERP / CRM / HR / Payroll / Inventory / Sales PostgreSQL Schema (44 Tables across 6 Schemas)

DROP SCHEMA IF EXISTS sales CASCADE;
DROP SCHEMA IF EXISTS inventory CASCADE;
DROP SCHEMA IF EXISTS crm CASCADE;
DROP SCHEMA IF EXISTS payroll CASCADE;
DROP SCHEMA IF EXISTS hr CASCADE;
DROP SCHEMA IF EXISTS org CASCADE;

CREATE SCHEMA org;
CREATE SCHEMA hr;
CREATE SCHEMA payroll;
CREATE SCHEMA crm;
CREATE SCHEMA inventory;
CREATE SCHEMA sales;

-- ============================================================================
-- 1. ORG SCHEMA (5 tables)
-- ============================================================================

CREATE TABLE org.companies (
    company_id SERIAL PRIMARY KEY,
    company_code VARCHAR(16) NOT NULL UNIQUE,
    legal_name VARCHAR(150) NOT NULL,
    dba_name VARCHAR(150),
    tax_id VARCHAR(32) NOT NULL UNIQUE,
    industry VARCHAR(80) NOT NULL,
    headquarters_city VARCHAR(80) NOT NULL,
    headquarters_state VARCHAR(40) NOT NULL,
    country_code CHAR(2) NOT NULL DEFAULT 'US',
    base_currency CHAR(3) NOT NULL DEFAULT 'USD',
    fiscal_year_start_month INT NOT NULL DEFAULT 1 CHECK (fiscal_year_start_month BETWEEN 1 AND 12),
    founded_date DATE NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE org.companies IS 'Legal corporate entities and subsidiaries.';

CREATE TABLE org.locations (
    location_id SERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES org.companies(company_id),
    location_code VARCHAR(20) NOT NULL UNIQUE,
    location_name VARCHAR(120) NOT NULL,
    location_type VARCHAR(30) NOT NULL CHECK (location_type IN ('Headquarters', 'Regional Office', 'Warehouse', 'Retail Hub', 'Remote Hub')),
    address_line1 VARCHAR(150) NOT NULL,
    address_line2 VARCHAR(100),
    city VARCHAR(80) NOT NULL,
    state_province VARCHAR(50) NOT NULL,
    postal_code VARCHAR(20) NOT NULL,
    country_code CHAR(2) NOT NULL DEFAULT 'US',
    region VARCHAR(40) NOT NULL CHECK (region IN ('Northeast', 'Southeast', 'Midwest', 'Southwest', 'West')),
    timezone VARCHAR(50) NOT NULL DEFAULT 'America/New_York',
    phone VARCHAR(30),
    square_footage INT CHECK (square_footage > 0),
    opened_date DATE NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE org.locations IS 'Physical offices, regional hubs, and warehouse sites.';

CREATE TABLE org.departments (
    department_id SERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES org.companies(company_id),
    location_id INT REFERENCES org.locations(location_id),
    parent_department_id INT REFERENCES org.departments(department_id),
    department_code VARCHAR(20) NOT NULL UNIQUE,
    department_name VARCHAR(100) NOT NULL,
    division VARCHAR(60) NOT NULL CHECK (division IN ('Operations', 'Revenue', 'Technology', 'Corporate', 'Supply Chain')),
    annual_budget NUMERIC(14,2) NOT NULL DEFAULT 0,
    headcount_cap INT NOT NULL DEFAULT 50,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE org.departments IS 'Organizational departments with hierarchical parent links and budgets.';

CREATE TABLE org.cost_centers (
    cost_center_id SERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES org.companies(company_id),
    department_id INT NOT NULL REFERENCES org.departments(department_id),
    cost_center_code VARCHAR(24) NOT NULL UNIQUE,
    cost_center_name VARCHAR(120) NOT NULL,
    gl_account_prefix VARCHAR(16) NOT NULL,
    quarterly_budget NUMERIC(14,2) NOT NULL,
    is_billable BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE org.cost_centers IS 'Accounting cost centers mapped to departments and GL prefixes.';

CREATE TABLE org.fiscal_periods (
    fiscal_period_id SERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES org.companies(company_id),
    fiscal_year INT NOT NULL,
    fiscal_quarter INT NOT NULL CHECK (fiscal_quarter BETWEEN 1 AND 4),
    period_month INT NOT NULL CHECK (period_month BETWEEN 1 AND 12),
    period_name VARCHAR(20) NOT NULL UNIQUE,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('Open', 'Closed', 'Auditing')),
    closed_at TIMESTAMPTZ
);
COMMENT ON TABLE org.fiscal_periods IS 'Monthly financial and reporting periods.';

-- ============================================================================
-- 2. HR SCHEMA (8 tables)
-- ============================================================================

CREATE TABLE hr.job_titles (
    job_title_id SERIAL PRIMARY KEY,
    department_id INT NOT NULL REFERENCES org.departments(department_id),
    job_code VARCHAR(24) NOT NULL UNIQUE,
    title_name VARCHAR(100) NOT NULL,
    job_level VARCHAR(20) NOT NULL CHECK (job_level IN ('Entry', 'Mid', 'Senior', 'Lead', 'Manager', 'Director', 'VP', 'Executive')),
    job_family VARCHAR(60) NOT NULL,
    is_exempt BOOLEAN NOT NULL DEFAULT TRUE,
    is_management BOOLEAN NOT NULL DEFAULT FALSE,
    min_grade INT NOT NULL DEFAULT 1,
    max_grade INT NOT NULL DEFAULT 10
);
COMMENT ON TABLE hr.job_titles IS 'Standardized job catalog, levels, and FLSA exempt status.';

CREATE TABLE hr.employees (
    employee_id SERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES org.companies(company_id),
    location_id INT NOT NULL REFERENCES org.locations(location_id),
    department_id INT NOT NULL REFERENCES org.departments(department_id),
    cost_center_id INT NOT NULL REFERENCES org.cost_centers(cost_center_id),
    job_title_id INT NOT NULL REFERENCES hr.job_titles(job_title_id),
    manager_id INT REFERENCES hr.employees(employee_id),
    employee_number VARCHAR(20) NOT NULL UNIQUE,
    first_name VARCHAR(60) NOT NULL,
    last_name VARCHAR(60) NOT NULL,
    work_email VARCHAR(120) NOT NULL UNIQUE,
    work_phone VARCHAR(30),
    ssn_last4 CHAR(4) NOT NULL,
    birth_date DATE NOT NULL,
    hire_date DATE NOT NULL,
    termination_date DATE,
    employment_status VARCHAR(20) NOT NULL CHECK (employment_status IN ('Active', 'On Leave', 'Terminated', 'Probation')),
    employment_type VARCHAR(20) NOT NULL CHECK (employment_type IN ('Full-Time', 'Part-Time', 'Contractor', 'Intern')),
    work_mode VARCHAR(20) NOT NULL CHECK (work_mode IN ('Onsite', 'Hybrid', 'Remote')),
    emergency_contact_name VARCHAR(100),
    emergency_contact_phone VARCHAR(30),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE hr.employees IS 'Master employee directory with org placement, manager hierarchy, and employment lifecycle.';
COMMENT ON COLUMN hr.employees.ssn_last4 IS 'Masked last 4 digits of SSN (PII).';

CREATE TABLE hr.employee_addresses (
    address_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    address_type VARCHAR(20) NOT NULL CHECK (address_type IN ('Home', 'Mailing', 'Tax Residence')),
    address_line1 VARCHAR(150) NOT NULL,
    city VARCHAR(80) NOT NULL,
    state_province VARCHAR(50) NOT NULL,
    postal_code VARCHAR(20) NOT NULL,
    country_code CHAR(2) NOT NULL DEFAULT 'US',
    is_primary BOOLEAN NOT NULL DEFAULT TRUE,
    effective_from DATE NOT NULL
);
COMMENT ON TABLE hr.employee_addresses IS 'Employee residential and tax addresses (PII).';

CREATE TABLE hr.employment_history (
    history_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    department_id INT NOT NULL REFERENCES org.departments(department_id),
    job_title_id INT NOT NULL REFERENCES hr.job_titles(job_title_id),
    location_id INT NOT NULL REFERENCES org.locations(location_id),
    change_type VARCHAR(30) NOT NULL CHECK (change_type IN ('Hire', 'Promotion', 'Transfer', 'Demotion', 'Reorg', 'Termination')),
    effective_date DATE NOT NULL,
    end_date DATE,
    reason_notes TEXT
);
COMMENT ON TABLE hr.employment_history IS 'Historical record of promotions, transfers, and role changes.';

CREATE TABLE hr.shifts (
    shift_id SERIAL PRIMARY KEY,
    location_id INT NOT NULL REFERENCES org.locations(location_id),
    shift_code VARCHAR(20) NOT NULL UNIQUE,
    shift_name VARCHAR(60) NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    break_minutes INT NOT NULL DEFAULT 30,
    shift_differential_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00
);
COMMENT ON TABLE hr.shifts IS 'Standard facility and office work shifts.';

CREATE TABLE hr.timesheets (
    timesheet_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    shift_id INT REFERENCES hr.shifts(shift_id),
    work_date DATE NOT NULL,
    regular_hours NUMERIC(5,2) NOT NULL DEFAULT 0 CHECK (regular_hours >= 0),
    overtime_hours NUMERIC(5,2) NOT NULL DEFAULT 0 CHECK (overtime_hours >= 0),
    pto_hours NUMERIC(5,2) NOT NULL DEFAULT 0 CHECK (pto_hours >= 0),
    billable_hours NUMERIC(5,2) NOT NULL DEFAULT 0 CHECK (billable_hours >= 0),
    status VARCHAR(20) NOT NULL CHECK (status IN ('Submitted', 'Approved', 'Rejected', 'Draft')),
    approved_by INT REFERENCES hr.employees(employee_id),
    approved_at TIMESTAMPTZ
);
COMMENT ON TABLE hr.timesheets IS 'Daily employee time tracking, overtime, and billable hours.';

CREATE TABLE hr.time_off_requests (
    request_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    leave_type VARCHAR(30) NOT NULL CHECK (leave_type IN ('PTO', 'Sick', 'Parental', 'Bereavement', 'Unpaid')),
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    total_hours NUMERIC(6,2) NOT NULL CHECK (total_hours > 0),
    status VARCHAR(20) NOT NULL CHECK (status IN ('Pending', 'Approved', 'Denied', 'Cancelled')),
    approved_by INT REFERENCES hr.employees(employee_id),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes TEXT
);
COMMENT ON TABLE hr.time_off_requests IS 'Employee leave and PTO requests.';

CREATE TABLE hr.performance_reviews (
    review_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    reviewer_id INT NOT NULL REFERENCES hr.employees(employee_id),
    fiscal_period_id INT REFERENCES org.fiscal_periods(fiscal_period_id),
    review_cycle VARCHAR(30) NOT NULL,
    review_date DATE NOT NULL,
    overall_rating NUMERIC(3,2) NOT NULL CHECK (overall_rating BETWEEN 1.00 AND 5.00),
    goal_attainment_pct NUMERIC(5,2) NOT NULL CHECK (goal_attainment_pct BETWEEN 0 AND 200),
    promotion_recommended BOOLEAN NOT NULL DEFAULT FALSE,
    merit_increase_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00,
    summary_comments TEXT
);
COMMENT ON TABLE hr.performance_reviews IS 'Annual and mid-year employee performance evaluations.';

-- ============================================================================
-- 3. PAYROLL SCHEMA (7 tables)
-- ============================================================================

CREATE TABLE payroll.salary_structures (
    structure_id SERIAL PRIMARY KEY,
    job_title_id INT NOT NULL REFERENCES hr.job_titles(job_title_id),
    grade_code VARCHAR(16) NOT NULL UNIQUE,
    pay_frequency VARCHAR(20) NOT NULL CHECK (pay_frequency IN ('Biweekly', 'Semi-Monthly', 'Monthly', 'Hourly')),
    min_annual_salary NUMERIC(12,2) NOT NULL,
    mid_annual_salary NUMERIC(12,2) NOT NULL,
    max_annual_salary NUMERIC(12,2) NOT NULL,
    target_bonus_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00,
    effective_year INT NOT NULL
);
COMMENT ON TABLE payroll.salary_structures IS 'Compensation bands and bonus targets by job title.';

CREATE TABLE payroll.employee_compensation (
    comp_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    structure_id INT REFERENCES payroll.salary_structures(structure_id),
    pay_type VARCHAR(20) NOT NULL CHECK (pay_type IN ('Salary', 'Hourly')),
    base_annual_salary NUMERIC(12,2) NOT NULL,
    hourly_rate NUMERIC(8,2) NOT NULL,
    commission_rate_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00,
    effective_from DATE NOT NULL,
    effective_to DATE,
    change_reason VARCHAR(60) NOT NULL,
    is_current BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE payroll.employee_compensation IS 'Current and historical base pay and commission rates per employee.';

CREATE TABLE payroll.benefit_plans (
    plan_id SERIAL PRIMARY KEY,
    plan_code VARCHAR(24) NOT NULL UNIQUE,
    plan_name VARCHAR(120) NOT NULL,
    plan_type VARCHAR(30) NOT NULL CHECK (plan_type IN ('Medical', 'Dental', 'Vision', '401k', 'Life Insurance', 'HSA')),
    carrier_name VARCHAR(80) NOT NULL,
    employee_monthly_cost NUMERIC(8,2) NOT NULL,
    employer_monthly_cost NUMERIC(8,2) NOT NULL,
    is_pretax BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE payroll.benefit_plans IS 'Available corporate health, dental, retirement, and insurance plans.';

CREATE TABLE payroll.employee_benefits (
    enrollment_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    plan_id INT NOT NULL REFERENCES payroll.benefit_plans(plan_id),
    coverage_tier VARCHAR(20) NOT NULL CHECK (coverage_tier IN ('Employee Only', 'Employee + Spouse', 'Employee + Family')),
    effective_date DATE NOT NULL,
    end_date DATE,
    employee_contribution NUMERIC(8,2) NOT NULL,
    employer_contribution NUMERIC(8,2) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('Active', 'Waived', 'Terminated'))
);
COMMENT ON TABLE payroll.employee_benefits IS 'Employee benefit plan enrollments and per-period contributions.';

CREATE TABLE payroll.payroll_runs (
    payroll_run_id SERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES org.companies(company_id),
    fiscal_period_id INT REFERENCES org.fiscal_periods(fiscal_period_id),
    run_code VARCHAR(30) NOT NULL UNIQUE,
    pay_period_start DATE NOT NULL,
    pay_period_end DATE NOT NULL,
    pay_date DATE NOT NULL,
    run_type VARCHAR(20) NOT NULL CHECK (run_type IN ('Regular', 'Bonus', 'Off-Cycle')),
    status VARCHAR(20) NOT NULL CHECK (status IN ('Draft', 'Processing', 'Approved', 'Paid', 'Voided')),
    total_gross_pay NUMERIC(14,2) NOT NULL DEFAULT 0,
    total_taxes NUMERIC(14,2) NOT NULL DEFAULT 0,
    total_deductions NUMERIC(14,2) NOT NULL DEFAULT 0,
    total_net_pay NUMERIC(14,2) NOT NULL DEFAULT 0,
    approved_by INT REFERENCES hr.employees(employee_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE payroll.payroll_runs IS 'Batch payroll run headers with totals and approval state.';

CREATE TABLE payroll.paystubs (
    paystub_id SERIAL PRIMARY KEY,
    payroll_run_id INT NOT NULL REFERENCES payroll.payroll_runs(payroll_run_id),
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    cost_center_id INT NOT NULL REFERENCES org.cost_centers(cost_center_id),
    regular_pay NUMERIC(10,2) NOT NULL DEFAULT 0,
    overtime_pay NUMERIC(10,2) NOT NULL DEFAULT 0,
    bonus_pay NUMERIC(10,2) NOT NULL DEFAULT 0,
    commission_pay NUMERIC(10,2) NOT NULL DEFAULT 0,
    gross_pay NUMERIC(10,2) NOT NULL,
    federal_tax NUMERIC(10,2) NOT NULL DEFAULT 0,
    state_tax NUMERIC(10,2) NOT NULL DEFAULT 0,
    fica_tax NUMERIC(10,2) NOT NULL DEFAULT 0,
    benefit_deductions NUMERIC(10,2) NOT NULL DEFAULT 0,
    retirement_401k NUMERIC(10,2) NOT NULL DEFAULT 0,
    net_pay NUMERIC(10,2) NOT NULL,
    payment_method VARCHAR(20) NOT NULL CHECK (payment_method IN ('Direct Deposit', 'Check', 'Wire')),
    bank_account_last4 CHAR(4),
    pay_date DATE NOT NULL
);
COMMENT ON TABLE payroll.paystubs IS 'Individual employee paystubs with earnings, tax withholdings, and net pay.';

CREATE TABLE payroll.tax_withholdings (
    withholding_id SERIAL PRIMARY KEY,
    employee_id INT NOT NULL REFERENCES hr.employees(employee_id),
    filing_status VARCHAR(30) NOT NULL CHECK (filing_status IN ('Single', 'Married Filing Jointly', 'Head of Household')),
    federal_allowances INT NOT NULL DEFAULT 1,
    extra_federal_withholding NUMERIC(8,2) NOT NULL DEFAULT 0.00,
    state_code CHAR(2) NOT NULL,
    state_allowances INT NOT NULL DEFAULT 1,
    is_exempt_federal BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE payroll.tax_withholdings IS 'Employee W-4 and state tax withholding elections.';

-- ============================================================================
-- 4. CRM SCHEMA (7 tables)
-- ============================================================================

CREATE TABLE crm.client_tiers (
    tier_id SERIAL PRIMARY KEY,
    tier_code VARCHAR(20) NOT NULL UNIQUE,
    tier_name VARCHAR(50) NOT NULL,
    discount_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00,
    default_credit_limit NUMERIC(12,2) NOT NULL,
    sla_response_hours INT NOT NULL,
    dedicated_rep_required BOOLEAN NOT NULL DEFAULT FALSE
);
COMMENT ON TABLE crm.client_tiers IS 'Customer tier definitions (Enterprise, Mid-Market, SMB, Strategic).';

CREATE TABLE crm.clients (
    client_id SERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES org.companies(company_id),
    tier_id INT NOT NULL REFERENCES crm.client_tiers(tier_id),
    account_manager_id INT REFERENCES hr.employees(employee_id),
    client_code VARCHAR(24) NOT NULL UNIQUE,
    company_name VARCHAR(150) NOT NULL,
    industry VARCHAR(80) NOT NULL,
    tax_id VARCHAR(32),
    website VARCHAR(150),
    lifecycle_stage VARCHAR(25) NOT NULL CHECK (lifecycle_stage IN ('Prospect', 'Active', 'At Risk', 'Churned', 'Paused')),
    credit_limit NUMERIC(12,2) NOT NULL,
    payment_terms_days INT NOT NULL DEFAULT 30,
    annual_revenue_est NUMERIC(14,2),
    employee_count_est INT,
    region VARCHAR(40) NOT NULL CHECK (region IN ('Northeast', 'Southeast', 'Midwest', 'Southwest', 'West')),
    onboarded_date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE crm.clients IS 'B2B client accounts, credit limits, and assigned account managers.';

CREATE TABLE crm.client_contacts (
    contact_id SERIAL PRIMARY KEY,
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    first_name VARCHAR(60) NOT NULL,
    last_name VARCHAR(60) NOT NULL,
    job_title VARCHAR(80),
    department VARCHAR(60),
    email VARCHAR(120) NOT NULL,
    phone VARCHAR(30),
    contact_role VARCHAR(30) NOT NULL CHECK (contact_role IN ('Decision Maker', 'Billing', 'Technical', 'Procurement', 'Executive Sponsor')),
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE crm.client_contacts IS 'Client stakeholder contacts and billing/procurement leads.';

CREATE TABLE crm.client_addresses (
    client_address_id SERIAL PRIMARY KEY,
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    address_type VARCHAR(20) NOT NULL CHECK (address_type IN ('Billing', 'Shipping', 'Headquarters')),
    address_line1 VARCHAR(150) NOT NULL,
    city VARCHAR(80) NOT NULL,
    state_province VARCHAR(50) NOT NULL,
    postal_code VARCHAR(20) NOT NULL,
    country_code CHAR(2) NOT NULL DEFAULT 'US',
    is_default BOOLEAN NOT NULL DEFAULT FALSE
);
COMMENT ON TABLE crm.client_addresses IS 'Client billing and shipping addresses.';

CREATE TABLE crm.contracts (
    contract_id SERIAL PRIMARY KEY,
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    owner_id INT NOT NULL REFERENCES hr.employees(employee_id),
    contract_number VARCHAR(30) NOT NULL UNIQUE,
    contract_type VARCHAR(30) NOT NULL CHECK (contract_type IN ('Master Service', 'Annual Supply', 'Enterprise License', 'Retainer')),
    status VARCHAR(20) NOT NULL CHECK (status IN ('Draft', 'Active', 'Pending Renewal', 'Expired', 'Terminated')),
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    total_contract_value NUMERIC(14,2) NOT NULL,
    annual_recurring_value NUMERIC(14,2) NOT NULL,
    auto_renew BOOLEAN NOT NULL DEFAULT TRUE,
    signed_date DATE
);
COMMENT ON TABLE crm.contracts IS 'Client service and supply agreements with TCV and ARR.';

CREATE TABLE crm.opportunities (
    opportunity_id SERIAL PRIMARY KEY,
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    owner_id INT NOT NULL REFERENCES hr.employees(employee_id),
    contract_id INT REFERENCES crm.contracts(contract_id),
    opportunity_name VARCHAR(150) NOT NULL,
    stage VARCHAR(30) NOT NULL CHECK (stage IN ('Discovery', 'Qualification', 'Proposal', 'Negotiation', 'Closed Won', 'Closed Lost')),
    expected_amount NUMERIC(12,2) NOT NULL,
    probability_pct INT NOT NULL CHECK (probability_pct BETWEEN 0 AND 100),
    lead_source VARCHAR(40) NOT NULL CHECK (lead_source IN ('Inbound', 'Outbound', 'Partner', 'Referral', 'Expansion')),
    expected_close_date DATE NOT NULL,
    closed_date DATE,
    loss_reason VARCHAR(100)
);
COMMENT ON TABLE crm.opportunities IS 'Sales pipeline opportunities and win/loss tracking.';

CREATE TABLE crm.support_tickets (
    ticket_id SERIAL PRIMARY KEY,
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    contact_id INT REFERENCES crm.client_contacts(contact_id),
    assigned_to INT REFERENCES hr.employees(employee_id),
    ticket_number VARCHAR(24) NOT NULL UNIQUE,
    subject VARCHAR(200) NOT NULL,
    category VARCHAR(40) NOT NULL CHECK (category IN ('Billing', 'Shipping', 'Product Defect', 'Account Access', 'Technical')),
    priority VARCHAR(20) NOT NULL CHECK (priority IN ('Low', 'Medium', 'High', 'Critical')),
    status VARCHAR(20) NOT NULL CHECK (status IN ('Open', 'In Progress', 'Waiting on Client', 'Resolved', 'Closed')),
    sla_breached BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);
COMMENT ON TABLE crm.support_tickets IS 'Client support tickets, SLA breach tracking, and resolution times.';

-- ============================================================================
-- 5. INVENTORY SCHEMA (9 tables)
-- ============================================================================

CREATE TABLE inventory.product_categories (
    category_id SERIAL PRIMARY KEY,
    parent_category_id INT REFERENCES inventory.product_categories(category_id),
    category_code VARCHAR(20) NOT NULL UNIQUE,
    category_name VARCHAR(80) NOT NULL,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE inventory.product_categories IS 'Hierarchical product catalog categories.';

CREATE TABLE inventory.suppliers (
    supplier_id SERIAL PRIMARY KEY,
    supplier_code VARCHAR(24) NOT NULL UNIQUE,
    supplier_name VARCHAR(150) NOT NULL,
    contact_name VARCHAR(100),
    contact_email VARCHAR(120),
    contact_phone VARCHAR(30),
    city VARCHAR(80) NOT NULL,
    state_province VARCHAR(50) NOT NULL,
    country_code CHAR(2) NOT NULL DEFAULT 'US',
    payment_terms_days INT NOT NULL DEFAULT 30,
    rating NUMERIC(3,2) NOT NULL DEFAULT 4.00 CHECK (rating BETWEEN 1.00 AND 5.00),
    is_preferred BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE inventory.suppliers IS 'External vendors and manufacturers supplying inventory.';

CREATE TABLE inventory.products (
    product_id SERIAL PRIMARY KEY,
    category_id INT NOT NULL REFERENCES inventory.product_categories(category_id),
    sku VARCHAR(32) NOT NULL UNIQUE,
    barcode VARCHAR(40),
    product_name VARCHAR(150) NOT NULL,
    brand VARCHAR(80) NOT NULL,
    unit_of_measure VARCHAR(20) NOT NULL DEFAULT 'Each',
    unit_cost NUMERIC(10,2) NOT NULL CHECK (unit_cost >= 0),
    list_price NUMERIC(10,2) NOT NULL CHECK (list_price >= 0),
    weight_kg NUMERIC(8,3),
    reorder_point INT NOT NULL DEFAULT 25,
    reorder_quantity INT NOT NULL DEFAULT 100,
    lead_time_days INT NOT NULL DEFAULT 7,
    is_serialized BOOLEAN NOT NULL DEFAULT FALSE,
    tax_category VARCHAR(30) NOT NULL DEFAULT 'Standard',
    status VARCHAR(20) NOT NULL CHECK (status IN ('Active', 'Discontinued', 'Backordered', 'Draft')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
COMMENT ON TABLE inventory.products IS 'Master product catalog with pricing, cost, and reorder thresholds.';

CREATE TABLE inventory.product_suppliers (
    product_supplier_id SERIAL PRIMARY KEY,
    product_id INT NOT NULL REFERENCES inventory.products(product_id),
    supplier_id INT NOT NULL REFERENCES inventory.suppliers(supplier_id),
    supplier_sku VARCHAR(40) NOT NULL,
    supplier_unit_cost NUMERIC(10,2) NOT NULL,
    min_order_qty INT NOT NULL DEFAULT 10,
    lead_time_days INT NOT NULL DEFAULT 7,
    is_primary_supplier BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (product_id, supplier_id)
);
COMMENT ON TABLE inventory.product_suppliers IS 'Mapping of products to approved suppliers and wholesale costs.';

CREATE TABLE inventory.warehouses (
    warehouse_id SERIAL PRIMARY KEY,
    location_id INT NOT NULL REFERENCES org.locations(location_id),
    manager_id INT REFERENCES hr.employees(employee_id),
    warehouse_code VARCHAR(20) NOT NULL UNIQUE,
    warehouse_name VARCHAR(120) NOT NULL,
    capacity_units INT NOT NULL,
    is_refrigerated BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE inventory.warehouses IS 'Fulfillment warehouses linked to physical locations and managers.';

CREATE TABLE inventory.warehouse_stock (
    stock_id SERIAL PRIMARY KEY,
    warehouse_id INT NOT NULL REFERENCES inventory.warehouses(warehouse_id),
    product_id INT NOT NULL REFERENCES inventory.products(product_id),
    quantity_on_hand INT NOT NULL DEFAULT 0,
    quantity_reserved INT NOT NULL DEFAULT 0,
    quantity_on_order INT NOT NULL DEFAULT 0,
    bin_location VARCHAR(24) NOT NULL,
    last_counted_at TIMESTAMPTZ,
    UNIQUE (warehouse_id, product_id)
);
COMMENT ON TABLE inventory.warehouse_stock IS 'Real-time stock levels per warehouse and product.';

CREATE TABLE inventory.stock_movements (
    movement_id SERIAL PRIMARY KEY,
    warehouse_id INT NOT NULL REFERENCES inventory.warehouses(warehouse_id),
    product_id INT NOT NULL REFERENCES inventory.products(product_id),
    performed_by INT REFERENCES hr.employees(employee_id),
    movement_type VARCHAR(25) NOT NULL CHECK (movement_type IN ('Inbound PO', 'Outbound Sale', 'Transfer In', 'Transfer Out', 'Adjustment', 'Return Restock', 'Damaged')),
    quantity_change INT NOT NULL,
    reference_type VARCHAR(30),
    reference_id INT,
    movement_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes TEXT
);
COMMENT ON TABLE inventory.stock_movements IS 'Immutable inventory ledger of all stock additions and deductions.';

CREATE TABLE inventory.purchase_orders (
    po_id SERIAL PRIMARY KEY,
    supplier_id INT NOT NULL REFERENCES inventory.suppliers(supplier_id),
    warehouse_id INT NOT NULL REFERENCES inventory.warehouses(warehouse_id),
    buyer_id INT NOT NULL REFERENCES hr.employees(employee_id),
    cost_center_id INT NOT NULL REFERENCES org.cost_centers(cost_center_id),
    po_number VARCHAR(30) NOT NULL UNIQUE,
    order_date DATE NOT NULL,
    expected_delivery_date DATE NOT NULL,
    received_date DATE,
    status VARCHAR(25) NOT NULL CHECK (status IN ('Draft', 'Submitted', 'Approved', 'Partially Received', 'Received', 'Cancelled')),
    subtotal NUMERIC(12,2) NOT NULL DEFAULT 0,
    tax_amount NUMERIC(10,2) NOT NULL DEFAULT 0,
    shipping_cost NUMERIC(10,2) NOT NULL DEFAULT 0,
    total_amount NUMERIC(12,2) NOT NULL DEFAULT 0
);
COMMENT ON TABLE inventory.purchase_orders IS 'Inbound supplier purchase orders for inventory replenishment.';

CREATE TABLE inventory.purchase_order_items (
    po_item_id SERIAL PRIMARY KEY,
    po_id INT NOT NULL REFERENCES inventory.purchase_orders(po_id),
    product_id INT NOT NULL REFERENCES inventory.products(product_id),
    quantity_ordered INT NOT NULL CHECK (quantity_ordered > 0),
    quantity_received INT NOT NULL DEFAULT 0 CHECK (quantity_received >= 0),
    unit_cost NUMERIC(10,2) NOT NULL,
    line_total NUMERIC(12,2) NOT NULL
);
COMMENT ON TABLE inventory.purchase_order_items IS 'Line items for supplier purchase orders.';

-- ============================================================================
-- 6. SALES SCHEMA (8 tables)
-- ============================================================================

CREATE TABLE sales.promotions (
    promotion_id SERIAL PRIMARY KEY,
    promo_code VARCHAR(30) NOT NULL UNIQUE,
    promo_name VARCHAR(100) NOT NULL,
    discount_type VARCHAR(20) NOT NULL CHECK (discount_type IN ('Percentage', 'Fixed Amount')),
    discount_value NUMERIC(8,2) NOT NULL,
    min_order_amount NUMERIC(10,2) NOT NULL DEFAULT 0,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE sales.promotions IS 'Promotional codes and volume discount campaigns.';

CREATE TABLE sales.orders (
    order_id SERIAL PRIMARY KEY,
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    contact_id INT REFERENCES crm.client_contacts(contact_id),
    shipping_address_id INT REFERENCES crm.client_addresses(client_address_id),
    sales_rep_id INT REFERENCES hr.employees(employee_id),
    warehouse_id INT NOT NULL REFERENCES inventory.warehouses(warehouse_id),
    promotion_id INT REFERENCES sales.promotions(promotion_id),
    fiscal_period_id INT REFERENCES org.fiscal_periods(fiscal_period_id),
    order_number VARCHAR(30) NOT NULL UNIQUE,
    order_date DATE NOT NULL,
    required_date DATE NOT NULL,
    shipped_date DATE,
    status VARCHAR(25) NOT NULL CHECK (status IN ('Pending', 'Confirmed', 'Processing', 'Shipped', 'Delivered', 'Cancelled', 'Returned')),
    order_channel VARCHAR(25) NOT NULL CHECK (order_channel IN ('Direct Sales', 'Portal', 'EDI', 'Partner')),
    subtotal NUMERIC(12,2) NOT NULL DEFAULT 0,
    discount_amount NUMERIC(10,2) NOT NULL DEFAULT 0,
    tax_amount NUMERIC(10,2) NOT NULL DEFAULT 0,
    shipping_cost NUMERIC(10,2) NOT NULL DEFAULT 0,
    total_amount NUMERIC(12,2) NOT NULL DEFAULT 0,
    currency CHAR(3) NOT NULL DEFAULT 'USD'
);
COMMENT ON TABLE sales.orders IS 'Client sales orders with rep attribution, warehouse fulfillment, and totals.';

CREATE TABLE sales.order_items (
    order_item_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES sales.orders(order_id),
    product_id INT NOT NULL REFERENCES inventory.products(product_id),
    quantity INT NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(10,2) NOT NULL,
    unit_cost NUMERIC(10,2) NOT NULL,
    discount_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00,
    line_total NUMERIC(12,2) NOT NULL
);
COMMENT ON TABLE sales.order_items IS 'Sales order line items including unit cost for gross margin analysis.';

CREATE TABLE sales.shipments (
    shipment_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES sales.orders(order_id),
    warehouse_id INT NOT NULL REFERENCES inventory.warehouses(warehouse_id),
    shipping_address_id INT REFERENCES crm.client_addresses(client_address_id),
    tracking_number VARCHAR(60) NOT NULL UNIQUE,
    carrier VARCHAR(40) NOT NULL CHECK (carrier IN ('FedEx', 'UPS', 'DHL', 'USPS', 'Freight')),
    service_level VARCHAR(30) NOT NULL CHECK (service_level IN ('Ground', '2-Day', 'Overnight', 'LTL Freight')),
    shipped_at TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ,
    status VARCHAR(25) NOT NULL CHECK (status IN ('Label Created', 'In Transit', 'Out for Delivery', 'Delivered', 'Exception')),
    freight_cost NUMERIC(10,2) NOT NULL DEFAULT 0
);
COMMENT ON TABLE sales.shipments IS 'Outbound order shipments and carrier tracking.';

CREATE TABLE sales.shipment_items (
    shipment_item_id SERIAL PRIMARY KEY,
    shipment_id INT NOT NULL REFERENCES sales.shipments(shipment_id),
    order_item_id INT NOT NULL REFERENCES sales.order_items(order_item_id),
    quantity_shipped INT NOT NULL CHECK (quantity_shipped > 0)
);
COMMENT ON TABLE sales.shipment_items IS 'Quantity of each order item included in a shipment.';

CREATE TABLE sales.returns (
    return_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES sales.orders(order_id),
    order_item_id INT NOT NULL REFERENCES sales.order_items(order_item_id),
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    warehouse_id INT NOT NULL REFERENCES inventory.warehouses(warehouse_id),
    rma_number VARCHAR(30) NOT NULL UNIQUE,
    return_date DATE NOT NULL,
    quantity_returned INT NOT NULL CHECK (quantity_returned > 0),
    reason VARCHAR(50) NOT NULL CHECK (reason IN ('Defective', 'Wrong Item', 'Damaged in Transit', 'No Longer Needed', 'Late Delivery')),
    refund_amount NUMERIC(10,2) NOT NULL DEFAULT 0,
    status VARCHAR(25) NOT NULL CHECK (status IN ('Requested', 'Approved', 'Received', 'Refunded', 'Rejected'))
);
COMMENT ON TABLE sales.returns IS 'Customer return merchandise authorizations (RMAs) and refunds.';

CREATE TABLE sales.invoices (
    invoice_id SERIAL PRIMARY KEY,
    order_id INT REFERENCES sales.orders(order_id),
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    contract_id INT REFERENCES crm.contracts(contract_id),
    fiscal_period_id INT REFERENCES org.fiscal_periods(fiscal_period_id),
    invoice_number VARCHAR(30) NOT NULL UNIQUE,
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    subtotal NUMERIC(12,2) NOT NULL,
    tax_amount NUMERIC(10,2) NOT NULL DEFAULT 0,
    total_amount NUMERIC(12,2) NOT NULL,
    amount_paid NUMERIC(12,2) NOT NULL DEFAULT 0,
    balance_due NUMERIC(12,2) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('Draft', 'Sent', 'Partially Paid', 'Paid', 'Overdue', 'Void'))
);
COMMENT ON TABLE sales.invoices IS 'Accounts receivable invoices and outstanding balances.';

CREATE TABLE sales.payments (
    payment_id SERIAL PRIMARY KEY,
    invoice_id INT NOT NULL REFERENCES sales.invoices(invoice_id),
    client_id INT NOT NULL REFERENCES crm.clients(client_id),
    payment_reference VARCHAR(40) NOT NULL UNIQUE,
    payment_date DATE NOT NULL,
    amount NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    payment_method VARCHAR(30) NOT NULL CHECK (payment_method IN ('ACH', 'Wire', 'Credit Card', 'Check')),
    status VARCHAR(20) NOT NULL CHECK (status IN ('Completed', 'Pending', 'Failed', 'Reversed'))
);
COMMENT ON TABLE sales.payments IS 'Client payments applied against invoices.';
