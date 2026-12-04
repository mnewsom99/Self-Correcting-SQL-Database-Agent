"""Deterministic, high-volume seeder for the 44-table Enterprise ERP PostgreSQL database."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import os
from pathlib import Path
import random
from typing import Any

from dotenv import load_dotenv
from faker import Faker
import psycopg

load_dotenv()

DEFAULT_DB_URL = "postgresql://erp_user:erp_password@localhost:5436/enterprise_erp"
SCHEMA_SQL_PATH = Path(__file__).resolve().parent / "schema_erp.sql"

REGIONS = ["Northeast", "Southeast", "Midwest", "Southwest", "West"]
INDUSTRIES = [
    "Manufacturing", "Healthcare", "Retail", "Logistics", "Financial Services",
    "Technology", "Construction", "Energy", "Hospitality", "Telecommunications",
]
DIVISIONS = ["Operations", "Revenue", "Technology", "Corporate", "Supply Chain"]


def _batched_insert(cur: psycopg.Cursor, sql: str, rows: list[tuple[Any, ...]]) -> None:
    if rows:
        cur.executemany(sql, rows)


def seed_database(db_url: str, seed: int = 42) -> None:
    rng = random.Random(seed)
    fake = Faker()
    Faker.seed(seed)

    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")

    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            print("1/7 Applying 44-table multi-schema DDL...")
            cur.execute(schema_sql)
            conn.commit()

            # ----------------------------------------------------------------
            # 1. ORG SCHEMA
            # ----------------------------------------------------------------
            print("2/7 Seeding org schema (companies, locations, departments, cost centers, fiscal periods)...")
            companies = [
                ("NS-US", "Northstar Enterprise Holdings Inc.", "Northstar Corp", "94-3829101", "Industrial & B2B Supply", "Chicago", "IL", "US", "USD", 1, date(2008, 3, 15), True),
                ("NS-WEST", "Northstar Pacific Distribution LLC", "Northstar West", "94-3829102", "Supply Chain & Logistics", "Seattle", "WA", "US", "USD", 1, date(2014, 7, 1), True),
                ("NS-TECH", "Northstar Systems & Services Inc.", "Northstar Tech", "94-3829103", "Enterprise Software", "Austin", "TX", "US", "USD", 1, date(2018, 1, 10), True),
            ]
            _batched_insert(
                cur,
                """INSERT INTO org.companies
                   (company_code, legal_name, dba_name, tax_id, industry, headquarters_city, headquarters_state, country_code, base_currency, fiscal_year_start_month, founded_date, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                companies,
            )

            location_specs = [
                (1, "LOC-CHI-HQ", "Chicago Corporate HQ", "Headquarters", "Chicago", "IL", "60601", "Midwest", 120000),
                (1, "LOC-NYC-REG", "New York Regional Office", "Regional Office", "New York", "NY", "10001", "Northeast", 45000),
                (1, "LOC-ATL-REG", "Atlanta Regional Office", "Regional Office", "Atlanta", "GA", "30303", "Southeast", 38000),
                (2, "LOC-SEA-HQ", "Seattle Pacific Hub", "Regional Office", "Seattle", "WA", "98101", "West", 52000),
                (3, "LOC-AUS-TEC", "Austin Tech Campus", "Regional Office", "Austin", "TX", "78701", "Southwest", 40000),
                (1, "LOC-CHI-WH1", "Chicago Central Fulfillment", "Warehouse", "Aurora", "IL", "60505", "Midwest", 240000),
                (1, "LOC-NJ-WH2", "Newark East Coast DC", "Warehouse", "Newark", "NJ", "07102", "Northeast", 210000),
                (2, "LOC-LAX-WH3", "Los Angeles West DC", "Warehouse", "Ontario", "CA", "91761", "West", 260000),
                (2, "LOC-DAL-WH4", "Dallas South Central DC", "Warehouse", "Irving", "TX", "75038", "Southwest", 195000),
                (1, "LOC-MIA-WH5", "Miami Southeast DC", "Warehouse", "Doral", "FL", "33166", "Southeast", 160000),
                (3, "LOC-DEN-WH6", "Denver Mountain DC", "Warehouse", "Aurora", "CO", "80011", "West", 140000),
                (3, "LOC-REM-01", "Remote Workforce Hub", "Remote Hub", "Austin", "TX", "78701", "Southwest", 5000),
            ]
            locations_rows = [
                (cid, code, name, ltype, fake.street_address(), None, city, st, zipc, "US", reg, "America/Chicago", fake.phone_number()[:20], sqft, date(2015, 1, 1) + timedelta(days=rng.randint(0, 2500)), True)
                for cid, code, name, ltype, city, st, zipc, reg, sqft in location_specs
            ]
            _batched_insert(
                cur,
                """INSERT INTO org.locations
                   (company_id, location_code, location_name, location_type, address_line1, address_line2, city, state_province, postal_code, country_code, region, timezone, phone, square_footage, opened_date, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                locations_rows,
            )

            dept_specs = [
                (1, 1, None, "DEPT-EXEC", "Executive Leadership", "Corporate", 2500000, 12),
                (1, 1, 1, "DEPT-FIN", "Finance & Accounting", "Corporate", 1800000, 25),
                (1, 1, 1, "DEPT-HR", "Human Resources & People", "Corporate", 1200000, 18),
                (1, 2, 1, "DEPT-SALES-E", "Enterprise Sales East", "Revenue", 3200000, 40),
                (2, 4, 1, "DEPT-SALES-W", "Enterprise Sales West", "Revenue", 2900000, 35),
                (1, 3, 1, "DEPT-CS", "Client Success & Support", "Revenue", 1900000, 35),
                (3, 5, 1, "DEPT-ENG", "Platform Engineering", "Technology", 4800000, 55),
                (3, 5, 7, "DEPT-DATA", "Data & Analytics", "Technology", 2100000, 22),
                (1, 6, 1, "DEPT-WH-OPS", "Warehouse Operations", "Supply Chain", 4200000, 80),
                (2, 8, 9, "DEPT-PROC", "Procurement & Vendor Mgmt", "Supply Chain", 1600000, 20),
                (2, 9, 9, "DEPT-LOG", "Logistics & Freight", "Supply Chain", 2400000, 30),
                (1, 1, 1, "DEPT-MKT", "Marketing & Demand Gen", "Revenue", 2200000, 24),
                (1, 1, 1, "DEPT-LEG", "Legal & Compliance", "Corporate", 1100000, 10),
                (3, 5, 7, "DEPT-IT", "Corporate IT & Security", "Technology", 1700000, 18),
                (1, 6, 9, "DEPT-QA", "Quality Assurance", "Operations", 1300000, 18),
            ]
            dept_rows = [(c, l, p, code, name, div, bud, cap, True) for c, l, p, code, name, div, bud, cap in dept_specs]
            _batched_insert(
                cur,
                """INSERT INTO org.departments
                   (company_id, location_id, parent_department_id, department_code, department_name, division, annual_budget, headcount_cap, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                dept_rows,
            )

            cc_rows = []
            for idx, (c, _, _, code, name, div, bud, _) in enumerate(dept_specs, 1):
                cc_rows.append((c, idx, f"CC-{1000 + idx * 10}", f"{name} Core", f"6{idx:02d}0", round(bud / 4.0, 2), div == "Revenue", True))
                if idx <= 5:
                    cc_rows.append((c, idx, f"CC-{2000 + idx * 10}", f"{name} Projects", f"7{idx:02d}0", round(bud / 8.0, 2), True, True))
            _batched_insert(
                cur,
                """INSERT INTO org.cost_centers
                   (company_id, department_id, cost_center_code, cost_center_name, gl_account_prefix, quarterly_budget, is_billable, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                cc_rows,
            )

            fp_rows = []
            for yr in (2025, 2026):
                for mo in range(1, 13):
                    start_d = date(yr, mo, 1)
                    end_d = (date(yr + (mo // 12), (mo % 12) + 1, 1) - timedelta(days=1))
                    qtr = (mo - 1) // 3 + 1
                    status = "Closed" if (yr == 2025 or mo <= 10) else "Open"
                    fp_rows.append((1, yr, qtr, mo, f"FY{yr}-M{mo:02d}", start_d, end_d, status, datetime(yr, mo, 28) if status == "Closed" else None))
            _batched_insert(
                cur,
                """INSERT INTO org.fiscal_periods
                   (company_id, fiscal_year, fiscal_quarter, period_month, period_name, start_date, end_date, status, closed_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                fp_rows,
            )
            conn.commit()

            # ----------------------------------------------------------------
            # 2. HR SCHEMA
            # ----------------------------------------------------------------
            print("3/7 Seeding hr schema (job titles, 250 employees, timesheets, reviews)...")
            job_specs = [
                (1, "EXEC-CEO", "Chief Executive Officer", "Executive", "Leadership", True, True, 9, 10),
                (1, "EXEC-CFO", "Chief Financial Officer", "Executive", "Finance", True, True, 9, 10),
                (2, "FIN-DIR", "Director of Finance", "Director", "Finance", True, True, 7, 8),
                (2, "FIN-ACC", "Senior Accountant", "Senior", "Finance", True, False, 4, 6),
                (2, "FIN-ANA", "Financial Analyst", "Mid", "Finance", True, False, 3, 5),
                (3, "HR-DIR", "HR Director", "Director", "Human Resources", True, True, 7, 8),
                (3, "HR-GEN", "HR Generalist", "Mid", "Human Resources", True, False, 3, 5),
                (3, "HR-PAY", "Payroll Specialist", "Mid", "Human Resources", False, False, 3, 5),
                (4, "SLS-VP-E", "VP of Sales", "VP", "Sales", True, True, 8, 9),
                (4, "SLS-AE-SR", "Senior Account Executive", "Senior", "Sales", True, False, 5, 7),
                (4, "SLS-AE", "Account Executive", "Mid", "Sales", True, False, 3, 5),
                (5, "SLS-MGR-W", "Regional Sales Manager", "Manager", "Sales", True, True, 6, 7),
                (5, "SLS-SDR", "Sales Development Rep", "Entry", "Sales", False, False, 1, 3),
                (6, "CS-MGR", "Client Success Manager", "Manager", "Support", True, True, 5, 7),
                (6, "CS-SPEC", "Support Specialist", "Mid", "Support", False, False, 2, 4),
                (7, "ENG-VP", "VP of Engineering", "VP", "Engineering", True, True, 8, 9),
                (7, "ENG-STF", "Staff Software Engineer", "Lead", "Engineering", True, False, 6, 8),
                (7, "ENG-SR", "Senior Software Engineer", "Senior", "Engineering", True, False, 5, 7),
                (7, "ENG-SWE", "Software Engineer", "Mid", "Engineering", True, False, 3, 5),
                (8, "DATA-LEAD", "Lead Data Engineer", "Lead", "Data", True, False, 6, 7),
                (8, "DATA-ANA", "Business Intelligence Analyst", "Mid", "Data", True, False, 3, 5),
                (9, "WH-MGR", "Warehouse Manager", "Manager", "Operations", True, True, 5, 6),
                (9, "WH-SUP", "Shift Supervisor", "Lead", "Operations", False, True, 3, 5),
                (9, "WH-ASSOC", "Warehouse Associate", "Entry", "Operations", False, False, 1, 3),
                (10, "PROC-MGR", "Procurement Manager", "Manager", "Supply Chain", True, True, 5, 7),
                (10, "PROC-BUY", "Senior Buyer", "Senior", "Supply Chain", True, False, 4, 6),
                (11, "LOG-COORD", "Logistics Coordinator", "Mid", "Supply Chain", False, False, 2, 4),
                (12, "MKT-MGR", "Marketing Manager", "Manager", "Marketing", True, True, 5, 7),
                (14, "IT-SEC", "Security Engineer", "Senior", "IT", True, False, 5, 7),
                (15, "QA-ENG", "Quality Assurance Specialist", "Mid", "Operations", False, False, 2, 4),
            ]
            _batched_insert(
                cur,
                """INSERT INTO hr.job_titles
                   (department_id, job_code, title_name, job_level, job_family, is_exempt, is_management, min_grade, max_grade)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                job_specs,
            )

            # Fetch dept/company/location mappings
            num_depts = len(dept_specs)
            num_locs = len(location_specs)
            num_ccs = len(cc_rows)

            emp_rows = []
            emp_meta = []  # store (emp_id, dept_id, job_id, is_exempt, hire_date, status)
            for i in range(1, 251):
                job_idx = 0 if i == 1 else (1 if i == 2 else rng.randint(2, len(job_specs) - 1))
                dept_id = job_specs[job_idx][0]
                comp_id = dept_specs[dept_id - 1][0]
                loc_id = dept_specs[dept_id - 1][1] or rng.randint(1, num_locs)
                cc_id = dept_id  # 1..15 match primary dept cost centers
                job_title_id = job_idx + 1
                if i <= 2:
                    mgr_id = None if i == 1 else 1
                elif i <= 20:
                    mgr_id = rng.choice([1, 2])
                else:
                    mgr_id = rng.randint(3, 20)

                fn = fake.first_name()
                ln = fake.last_name()
                email = f"{fn.lower()}.{ln.lower()}.{i}@northstarcorp.com"
                hire_d = date(2016, 1, 1) + timedelta(days=rng.randint(0, 3600))
                if hire_d > date(2026, 9, 1):
                    hire_d = date(2025, 6, 1)
                status = rng.choices(["Active", "On Leave", "Terminated", "Probation"], weights=[82, 4, 9, 5])[0]
                term_d = (hire_d + timedelta(days=rng.randint(120, 900))) if status == "Terminated" else None
                if term_d and term_d > date(2026, 11, 1):
                    term_d = date(2026, 10, 15)
                emp_type = rng.choices(["Full-Time", "Part-Time", "Contractor", "Intern"], weights=[84, 7, 6, 3])[0]
                work_mode = rng.choices(["Onsite", "Hybrid", "Remote"], weights=[40, 35, 25])[0]
                emp_rows.append((
                    comp_id, loc_id, dept_id, cc_id, job_title_id, mgr_id,
                    f"EMP-{10000 + i}", fn, ln, email, fake.phone_number()[:20],
                    f"{rng.randint(1000, 9999)}", fake.date_of_birth(minimum_age=22, maximum_age=64),
                    hire_d, term_d, status, emp_type, work_mode,
                    fake.name(), fake.phone_number()[:20],
                ))
                emp_meta.append((i, dept_id, job_title_id, job_specs[job_idx][5], hire_d, status, cc_id, loc_id))

            _batched_insert(
                cur,
                """INSERT INTO hr.employees
                   (company_id, location_id, department_id, cost_center_id, job_title_id, manager_id, employee_number,
                    first_name, last_name, work_email, work_phone, ssn_last4, birth_date, hire_date, termination_date,
                    employment_status, employment_type, work_mode, emergency_contact_name, emergency_contact_phone)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                emp_rows,
            )

            emp_addr_rows = [
                (eid, "Home", fake.street_address(), fake.city(), fake.state_abbr(), fake.zipcode(), "US", True, hire_d)
                for eid, _, _, _, hire_d, _, _, _ in emp_meta
            ]
            _batched_insert(
                cur,
                """INSERT INTO hr.employee_addresses
                   (employee_id, address_type, address_line1, city, state_province, postal_code, country_code, is_primary, effective_from)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                emp_addr_rows,
            )

            hist_rows = []
            for eid, dept_id, job_id, _, hire_d, status, _, loc_id in emp_meta:
                hist_rows.append((eid, dept_id, job_id, loc_id, "Hire", hire_d, None, "Initial onboarding"))
                if rng.random() < 0.35:
                    promo_d = hire_d + timedelta(days=rng.randint(250, 700))
                    if promo_d < date(2026, 11, 1):
                        hist_rows.append((eid, dept_id, job_id, loc_id, rng.choice(["Promotion", "Transfer"]), promo_d, None, "Annual cycle review"))
            _batched_insert(
                cur,
                """INSERT INTO hr.employment_history
                   (employee_id, department_id, job_title_id, location_id, change_type, effective_date, end_date, reason_notes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                hist_rows,
            )

            shift_rows = [
                (6, "SH-DAY-A", "Day Shift A", "08:00", "16:30", 30, 0.00),
                (6, "SH-SWING-B", "Swing Shift B", "16:00", "00:30", 30, 7.50),
                (7, "SH-NIGHT-C", "Night Shift C", "00:00", "08:30", 30, 12.00),
                (8, "SH-WEST-DAY", "West Coast Day", "07:30", "16:00", 30, 0.00),
                (1, "SH-CORP", "Corporate Core", "09:00", "17:30", 30, 0.00),
                (5, "SH-TECH", "Tech Core", "09:30", "18:00", 30, 0.00),
            ]
            _batched_insert(
                cur,
                """INSERT INTO hr.shifts (location_id, shift_code, shift_name, start_time, end_time, break_minutes, shift_differential_pct)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                shift_rows,
            )

            ts_rows = []
            for eid, _, _, is_exempt, _, status, _, _ in emp_meta:
                if status == "Terminated":
                    continue
                for d_off in range(0, 90, 5):  # ~18 workdays sampled per active employee -> ~4,100 rows
                    wd = date(2026, 8, 1) + timedelta(days=d_off + rng.randint(0, 3))
                    ot = round(rng.uniform(0.5, 4.0), 2) if (not is_exempt and rng.random() < 0.30) else 0.0
                    pto = 8.0 if rng.random() < 0.04 else 0.0
                    reg = 0.0 if pto > 0 else 8.0
                    bill = round(reg * rng.uniform(0.4, 0.9), 2)
                    ts_rows.append((eid, rng.randint(1, 6), wd, reg, ot, pto, bill, rng.choices(["Approved", "Submitted", "Draft"], weights=[85, 10, 5])[0], rng.randint(3, 20), datetime.now()))
            _batched_insert(
                cur,
                """INSERT INTO hr.timesheets
                   (employee_id, shift_id, work_date, regular_hours, overtime_hours, pto_hours, billable_hours, status, approved_by, approved_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                ts_rows,
            )

            tor_rows = []
            for _ in range(400):
                eid = rng.randint(1, 250)
                sd = date(2025, 1, 1) + timedelta(days=rng.randint(0, 680))
                days = rng.randint(1, 5)
                tor_rows.append((eid, rng.choice(["PTO", "Sick", "Parental", "Bereavement", "Unpaid"]), sd, sd + timedelta(days=days - 1), days * 8.0, rng.choices(["Approved", "Pending", "Denied"], weights=[78, 15, 7])[0], rng.randint(3, 20), "Scheduled leave"))
            _batched_insert(
                cur,
                """INSERT INTO hr.time_off_requests
                   (employee_id, leave_type, start_date, end_date, total_hours, status, approved_by, notes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                tor_rows,
            )

            rev_rows = []
            for eid in range(3, 251):
                for yr_cycle, fp_id, rdate in [("2025 Annual", 12, date(2025, 12, 15)), ("2026 Mid-Year", 18, date(2026, 6, 20))]:
                    if rng.random() < 0.75:
                        rating = round(rng.uniform(2.5, 5.0), 2)
                        rev_rows.append((eid, rng.randint(1, 20), fp_id, yr_cycle, rdate, rating, round(rng.uniform(70, 125), 2), rating >= 4.3, round(rng.uniform(2.0, 8.0), 2) if rating >= 3.5 else 0.0, "Performance review completed."))
            _batched_insert(
                cur,
                """INSERT INTO hr.performance_reviews
                   (employee_id, reviewer_id, fiscal_period_id, review_cycle, review_date, overall_rating, goal_attainment_pct, promotion_recommended, merit_increase_pct, summary_comments)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                rev_rows,
            )
            conn.commit()

            # ----------------------------------------------------------------
            # 3. PAYROLL SCHEMA
            # ----------------------------------------------------------------
            print("4/7 Seeding payroll schema (structures, benefits, 24 payroll runs, 5,000+ paystubs)...")
            sal_struct_rows = []
            base_by_level = {"Entry": 48000, "Mid": 78000, "Senior": 115000, "Lead": 140000, "Manager": 135000, "Director": 175000, "VP": 225000, "Executive": 340000}
            for jid, jspec in enumerate(job_specs, 1):
                mid = base_by_level[jspec[3]]
                freq = "Biweekly" if jspec[5] else "Hourly"
                sal_struct_rows.append((jid, f"GRD-{jid:02d}", freq, round(mid * 0.8, 2), float(mid), round(mid * 1.25, 2), 10.0 if jspec[6] else 5.0, 2026))
            _batched_insert(
                cur,
                """INSERT INTO payroll.salary_structures
                   (job_title_id, grade_code, pay_frequency, min_annual_salary, mid_annual_salary, max_annual_salary, target_bonus_pct, effective_year)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                sal_struct_rows,
            )

            comp_rows = []
            emp_salary_map: dict[int, tuple[float, float, str]] = {}
            for eid, dept_id, jid, is_exempt, hire_d, _, _, _ in emp_meta:
                mid = base_by_level[job_specs[jid - 1][3]]
                annual = round(mid * rng.uniform(0.85, 1.20), 2)
                hourly = round(annual / 2080.0, 2)
                pay_type = "Salary" if is_exempt else "Hourly"
                comm = round(rng.uniform(2.0, 6.5), 2) if dept_id in (4, 5) else 0.0
                comp_rows.append((eid, jid, pay_type, annual, hourly, comm, hire_d, None, "Current compensation", True))
                emp_salary_map[eid] = (annual, comm, pay_type)
            _batched_insert(
                cur,
                """INSERT INTO payroll.employee_compensation
                   (employee_id, structure_id, pay_type, base_annual_salary, hourly_rate, commission_rate_pct, effective_from, effective_to, change_reason, is_current)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                comp_rows,
            )

            benefit_plans = [
                ("MED-PPO", "BlueCross PPO Gold", "Medical", "BlueCross", 180.00, 620.00, True, True),
                ("MED-HDHP", "Aetna HDHP + HSA", "Medical", "Aetna", 95.00, 480.00, True, True),
                ("DEN-PLUS", "Delta Dental Plus", "Dental", "Delta Dental", 22.00, 55.00, True, True),
                ("VIS-PRO", "VSP Vision Care", "Vision", "VSP", 10.00, 20.00, True, True),
                ("RET-401K", "Fidelity 401(k) Match", "401k", "Fidelity", 0.00, 250.00, True, True),
                ("LIFE-2X", "MetLife 2x Salary", "Life Insurance", "MetLife", 15.00, 35.00, False, True),
            ]
            _batched_insert(
                cur,
                """INSERT INTO payroll.benefit_plans
                   (plan_code, plan_name, plan_type, carrier_name, employee_monthly_cost, employer_monthly_cost, is_pretax, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                benefit_plans,
            )

            eb_rows = []
            for eid, _, _, _, hire_d, status, _, _ in emp_meta:
                if status == "Terminated":
                    continue
                for pid in (rng.choice([1, 2]), 3, 5):
                    tier = rng.choice(["Employee Only", "Employee + Spouse", "Employee + Family"])
                    mult = 1.0 if tier == "Employee Only" else (1.6 if tier == "Employee + Spouse" else 2.2)
                    emp_c = round(benefit_plans[pid - 1][4] * mult, 2)
                    empr_c = round(benefit_plans[pid - 1][5] * mult, 2)
                    eb_rows.append((eid, pid, tier, hire_d, None, emp_c, empr_c, "Active"))
            _batched_insert(
                cur,
                """INSERT INTO payroll.employee_benefits
                   (employee_id, plan_id, coverage_tier, effective_date, end_date, employee_contribution, employer_contribution, status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                eb_rows,
            )

            # 24 monthly payroll runs (2025-01 through 2026-12)
            pr_rows = []
            paystub_rows = []
            for fp_idx in range(1, 24):  # 23 completed/approved runs
                yr = 2025 + (fp_idx - 1) // 12
                mo = ((fp_idx - 1) % 12) + 1
                p_start = date(yr, mo, 1)
                p_end = (date(yr + (mo // 12), (mo % 12) + 1, 1) - timedelta(days=1))
                p_date = p_end
                run_gross = 0.0
                run_tax = 0.0
                run_ded = 0.0
                run_net = 0.0

                for eid, dept_id, _, _, hire_d, status, cc_id, _ in emp_meta:
                    if hire_d > p_end or (status == "Terminated" and fp_idx > 20):
                        continue
                    annual, comm_pct, pay_type = emp_salary_map[eid]
                    reg_pay = round(annual / 12.0, 2)
                    ot_pay = round(rng.uniform(150, 950), 2) if (pay_type == "Hourly" and rng.random() < 0.35) else 0.0
                    bonus_pay = round(annual * 0.08, 2) if (mo == 12 and rng.random() < 0.6) else 0.0
                    comm_pay = round(rng.uniform(400, 3500) * (comm_pct / 5.0), 2) if comm_pct > 0 else 0.0
                    gross = round(reg_pay + ot_pay + bonus_pay + comm_pay, 2)
                    fed = round(gross * 0.18, 2)
                    state_t = round(gross * 0.05, 2)
                    fica = round(gross * 0.0765, 2)
                    ben = round(rng.uniform(180, 450), 2)
                    ret_401k = round(gross * 0.05, 2)
                    net = round(gross - fed - state_t - fica - ben - ret_401k, 2)

                    run_gross += gross
                    run_tax += (fed + state_t + fica)
                    run_ded += (ben + ret_401k)
                    run_net += net

                    paystub_rows.append((
                        fp_idx, eid, cc_id, reg_pay, ot_pay, bonus_pay, comm_pay, gross,
                        fed, state_t, fica, ben, ret_401k, net,
                        rng.choices(["Direct Deposit", "Check"], weights=[94, 6])[0],
                        f"{rng.randint(1000, 9999)}", p_date,
                    ))

                pr_rows.append((
                    1, fp_idx, f"PR-{yr}-{mo:02d}", p_start, p_end, p_date, "Regular",
                    "Paid" if fp_idx <= 22 else "Approved",
                    round(run_gross, 2), round(run_tax, 2), round(run_ded, 2), round(run_net, 2), 2,
                ))

            _batched_insert(
                cur,
                """INSERT INTO payroll.payroll_runs
                   (company_id, fiscal_period_id, run_code, pay_period_start, pay_period_end, pay_date, run_type, status, total_gross_pay, total_taxes, total_deductions, total_net_pay, approved_by)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                pr_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO payroll.paystubs
                   (payroll_run_id, employee_id, cost_center_id, regular_pay, overtime_pay, bonus_pay, commission_pay, gross_pay,
                    federal_tax, state_tax, fica_tax, benefit_deductions, retirement_401k, net_pay, payment_method, bank_account_last4, pay_date)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                paystub_rows,
            )

            wh_tax_rows = [
                (eid, rng.choice(["Single", "Married Filing Jointly", "Head of Household"]), rng.randint(0, 3), 0.0, rng.choice(["IL", "NY", "CA", "TX", "WA", "GA"]), 1, False)
                for eid in range(1, 251)
            ]
            _batched_insert(
                cur,
                """INSERT INTO payroll.tax_withholdings
                   (employee_id, filing_status, federal_allowances, extra_federal_withholding, state_code, state_allowances, is_exempt_federal)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                wh_tax_rows,
            )
            conn.commit()

            # ----------------------------------------------------------------
            # 4. CRM SCHEMA
            # ----------------------------------------------------------------
            print("5/7 Seeding crm schema (300 clients, contacts, contracts, opportunities, tickets)...")
            tier_rows = [
                ("STRAT", "Strategic Enterprise", 15.00, 500000.00, 4, True),
                ("ENT", "Enterprise", 10.00, 250000.00, 8, True),
                ("MID", "Mid-Market", 5.00, 100000.00, 24, False),
                ("SMB", "Small Business", 0.00, 25000.00, 48, False),
            ]
            _batched_insert(
                cur,
                """INSERT INTO crm.client_tiers
                   (tier_code, tier_name, discount_pct, default_credit_limit, sla_response_hours, dedicated_rep_required)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                tier_rows,
            )

            sales_rep_ids = [eid for eid, dept_id, *_ in emp_meta if dept_id in (4, 5)] or [10, 11, 12]
            support_rep_ids = [eid for eid, dept_id, *_ in emp_meta if dept_id == 6] or [14, 15]

            client_rows = []
            for cid in range(1, 301):
                tid = rng.choices([1, 2, 3, 4], weights=[10, 25, 35, 30])[0]
                stage = rng.choices(["Active", "Prospect", "At Risk", "Churned", "Paused"], weights=[68, 10, 10, 8, 4])[0]
                cname = fake.company()
                client_rows.append((
                    1, tid, rng.choice(sales_rep_ids), f"CLI-{1000 + cid}", cname,
                    rng.choice(INDUSTRIES), f"{rng.randint(10,99)}-{rng.randint(1000000,9999999)}",
                    f"https://www.{cname.lower().replace(' ', '').replace(',', '').replace('.', '')[:18]}.com",
                    stage, tier_rows[tid - 1][3], rng.choice([15, 30, 45, 60]),
                    round(rng.uniform(500000, 250000000), 2), rng.randint(25, 15000),
                    rng.choice(REGIONS), date(2019, 1, 1) + timedelta(days=rng.randint(0, 2400)),
                ))
            _batched_insert(
                cur,
                """INSERT INTO crm.clients
                   (company_id, tier_id, account_manager_id, client_code, company_name, industry, tax_id, website, lifecycle_stage,
                    credit_limit, payment_terms_days, annual_revenue_est, employee_count_est, region, onboarded_date)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                client_rows,
            )

            contact_rows = []
            addr_rows = []
            for cid in range(1, 301):
                for j in range(2):
                    fn, ln = fake.first_name(), fake.last_name()
                    contact_rows.append((
                        cid, fn, ln, rng.choice(["VP Operations", "Controller", "Procurement Lead", "CTO", "Plant Manager"]),
                        rng.choice(["Operations", "Finance", "Procurement", "IT"]),
                        f"{fn.lower()}.{ln.lower()}.{cid}.{j}@clientmail.com", fake.phone_number()[:20],
                        rng.choice(["Decision Maker", "Billing", "Technical", "Procurement", "Executive Sponsor"]),
                        j == 0, True,
                    ))
                addr_rows.append((cid, "Billing", fake.street_address(), fake.city(), fake.state_abbr(), fake.zipcode(), "US", True))
                addr_rows.append((cid, "Shipping", fake.street_address(), fake.city(), fake.state_abbr(), fake.zipcode(), "US", True))
            _batched_insert(
                cur,
                """INSERT INTO crm.client_contacts
                   (client_id, first_name, last_name, job_title, department, email, phone, contact_role, is_primary, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                contact_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO crm.client_addresses
                   (client_id, address_type, address_line1, city, state_province, postal_code, country_code, is_default)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                addr_rows,
            )

            contract_rows = []
            for idx in range(1, 351):
                cid = rng.randint(1, 300)
                sd = date(2024, 1, 1) + timedelta(days=rng.randint(0, 700))
                ed = sd + timedelta(days=rng.choice([365, 730, 1095]))
                arr = round(rng.uniform(18000, 280000), 2)
                tcv = round(arr * ((ed - sd).days / 365.0), 2)
                contract_rows.append((
                    cid, rng.choice(sales_rep_ids), f"CTR-{2024000 + idx}",
                    rng.choice(["Master Service", "Annual Supply", "Enterprise License", "Retainer"]),
                    rng.choices(["Active", "Pending Renewal", "Expired", "Draft"], weights=[62, 18, 14, 6])[0],
                    sd, ed, tcv, arr, rng.random() < 0.75, sd - timedelta(days=5),
                ))
            _batched_insert(
                cur,
                """INSERT INTO crm.contracts
                   (client_id, owner_id, contract_number, contract_type, status, start_date, end_date, total_contract_value, annual_recurring_value, auto_renew, signed_date)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                contract_rows,
            )

            opp_rows = []
            for idx in range(1, 501):
                cid = rng.randint(1, 300)
                stage = rng.choices(["Discovery", "Qualification", "Proposal", "Negotiation", "Closed Won", "Closed Lost"], weights=[12, 15, 18, 15, 25, 15])[0]
                prob = {"Discovery": 15, "Qualification": 30, "Proposal": 55, "Negotiation": 75, "Closed Won": 100, "Closed Lost": 0}[stage]
                ecd = date(2025, 6, 1) + timedelta(days=rng.randint(0, 550))
                cd = ecd if stage in ("Closed Won", "Closed Lost") else None
                opp_rows.append((
                    cid, rng.choice(sales_rep_ids), rng.randint(1, 350) if stage == "Closed Won" else None,
                    f"{fake.bs().title()[:40]} Expansion", stage, round(rng.uniform(15000, 350000), 2), prob,
                    rng.choice(["Inbound", "Outbound", "Partner", "Referral", "Expansion"]),
                    ecd, cd, "Budget freeze" if stage == "Closed Lost" else None,
                ))
            _batched_insert(
                cur,
                """INSERT INTO crm.opportunities
                   (client_id, owner_id, contract_id, opportunity_name, stage, expected_amount, probability_pct, lead_source, expected_close_date, closed_date, loss_reason)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                opp_rows,
            )

            ticket_rows = []
            for idx in range(1, 601):
                cid = rng.randint(1, 300)
                st = rng.choices(["Open", "In Progress", "Waiting on Client", "Resolved", "Closed"], weights=[15, 18, 10, 27, 30])[0]
                c_at = datetime(2026, 1, 1) + timedelta(days=rng.randint(0, 320), hours=rng.randint(0, 23))
                r_at = (c_at + timedelta(hours=rng.randint(2, 72))) if st in ("Resolved", "Closed") else None
                ticket_rows.append((
                    cid, (cid - 1) * 2 + 1, rng.choice(support_rep_ids), f"TKT-{50000 + idx}",
                    rng.choice(["Invoice discrepancy on net-30", "Delayed freight shipment", "Damaged pallet on arrival", "Portal SSO access issue", "API webhook timeout"]),
                    rng.choice(["Billing", "Shipping", "Product Defect", "Account Access", "Technical"]),
                    rng.choices(["Low", "Medium", "High", "Critical"], weights=[25, 45, 22, 8])[0],
                    st, rng.random() < 0.14, c_at, r_at,
                ))
            _batched_insert(
                cur,
                """INSERT INTO crm.support_tickets
                   (client_id, contact_id, assigned_to, ticket_number, subject, category, priority, status, sla_breached, created_at, resolved_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                ticket_rows,
            )
            conn.commit()

            # ----------------------------------------------------------------
            # 5. INVENTORY SCHEMA
            # ----------------------------------------------------------------
            print("6/7 Seeding inventory schema (400 products, 6 warehouses, stock, movements, POs)...")
            cat_specs = [
                (None, "CAT-HW", "Industrial Hardware"),
                (None, "CAT-EL", "Electronics & Sensors"),
                (None, "CAT-PKG", "Packaging & Shipping"),
                (None, "CAT-SAF", "Safety & PPE"),
                (None, "CAT-CLD", "Cold Chain Supplies"),
                (1, "CAT-HW-FAST", "Fasteners & Valves"),
                (1, "CAT-HW-TOOL", "Power Tools"),
                (2, "CAT-EL-IOT", "IoT Trackers"),
                (2, "CAT-EL-PWR", "Power & Batteries"),
                (3, "CAT-PKG-BOX", "Corrugated Cartons"),
                (3, "CAT-PKG-PAL", "Pallets & Wrap"),
                (4, "CAT-SAF-GLV", "Gloves & Eyewear"),
                (4, "CAT-SAF-HI", "High-Vis Apparel"),
                (5, "CAT-CLD-GEL", "Thermal Gel Packs"),
                (5, "CAT-CLD-MON", "Temp Data Loggers"),
            ]
            _batched_insert(
                cur,
                """INSERT INTO inventory.product_categories (parent_category_id, category_code, category_name, description, is_active)
                   VALUES (%s,%s,%s,%s,%s)""",
                [(p, c, n, f"{n} catalog line", True) for p, c, n in cat_specs],
            )

            sup_rows = [
                (f"SUP-{100 + i}", f"{fake.company()} Supply", fake.name(), fake.email(), fake.phone_number()[:20],
                 fake.city(), fake.state_abbr(), "US", rng.choice([15, 30, 45, 60]), round(rng.uniform(3.2, 5.0), 2), i <= 12, True)
                for i in range(1, 46)
            ]
            _batched_insert(
                cur,
                """INSERT INTO inventory.suppliers
                   (supplier_code, supplier_name, contact_name, contact_email, contact_phone, city, state_province, country_code, payment_terms_days, rating, is_preferred, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                sup_rows,
            )

            prod_rows = []
            prod_costs: dict[int, tuple[float, float]] = {}
            for pid in range(1, 401):
                cat_id = rng.randint(6, len(cat_specs))
                ucost = round(rng.uniform(4.5, 420.0), 2)
                lprice = round(ucost * rng.uniform(1.35, 2.25), 2)
                prod_costs[pid] = (ucost, lprice)
                prod_rows.append((
                    cat_id, f"SKU-{10000 + pid}", f"890{rng.randint(100000000, 999999999)}",
                    f"{fake.word().title()} {rng.choice(['Pro', 'Industrial', 'Max', 'Lite', 'Heavy-Duty'])} {pid}",
                    rng.choice(["ApexInd", "Northstar", "Vanguard", "TitanGear", "PulseTech"]),
                    rng.choice(["Each", "Box", "Case", "Pallet"]),
                    ucost, lprice, round(rng.uniform(0.2, 45.0), 3),
                    rng.choice([20, 35, 50, 75]), rng.choice([100, 150, 250]), rng.randint(3, 21),
                    cat_id in (8, 15), "Standard", rng.choices(["Active", "Backordered", "Discontinued"], weights=[88, 7, 5])[0],
                ))
            _batched_insert(
                cur,
                """INSERT INTO inventory.products
                   (category_id, sku, barcode, product_name, brand, unit_of_measure, unit_cost, list_price, weight_kg, reorder_point, reorder_quantity, lead_time_days, is_serialized, tax_category, status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                prod_rows,
            )

            ps_rows = []
            for pid in range(1, 401):
                s1 = rng.randint(1, 45)
                ps_rows.append((pid, s1, f"VS-{pid}-{s1}", prod_costs[pid][0], 10, rng.randint(3, 14), True))
                if rng.random() < 0.65:
                    s2 = (s1 % 45) + 1
                    ps_rows.append((pid, s2, f"VS-{pid}-{s2}", round(prod_costs[pid][0] * 1.05, 2), 20, rng.randint(5, 21), False))
            _batched_insert(
                cur,
                """INSERT INTO inventory.product_suppliers
                   (product_id, supplier_id, supplier_sku, supplier_unit_cost, min_order_qty, lead_time_days, is_primary_supplier)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                ps_rows,
            )

            wh_rows = [
                (6, rng.randint(3, 20), "WH-CHI", "Chicago Central DC", 500000, False, True),
                (7, rng.randint(3, 20), "WH-NJ", "Newark East DC", 420000, True, True),
                (8, rng.randint(3, 20), "WH-LAX", "Los Angeles West DC", 480000, True, True),
                (9, rng.randint(3, 20), "WH-DAL", "Dallas South DC", 360000, False, True),
                (10, rng.randint(3, 20), "WH-MIA", "Miami Southeast DC", 310000, True, True),
                (11, rng.randint(3, 20), "WH-DEN", "Denver Mountain DC", 250000, False, True),
            ]
            _batched_insert(
                cur,
                """INSERT INTO inventory.warehouses
                   (location_id, manager_id, warehouse_code, warehouse_name, capacity_units, is_refrigerated, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                wh_rows,
            )

            ws_rows = []
            sm_rows = []
            for wid in range(1, 7):
                for pid in range(1, 401):
                    if rng.random() < 0.78:
                        # ~15% intentionally low stock below reorder_point
                        qoh = rng.randint(2, 25) if rng.random() < 0.15 else rng.randint(40, 600)
                        qres = rng.randint(0, min(qoh, 30))
                        qoo = rng.choice([0, 0, 0, 100, 200])
                        ws_rows.append((wid, pid, qoh, qres, qoo, f"A{rng.randint(1,20):02d}-R{rng.randint(1,9)}", datetime(2026, 11, 1)))
                        if rng.random() < 0.45:
                            sm_rows.append((wid, pid, rng.randint(1, 250), rng.choice(["Inbound PO", "Outbound Sale", "Adjustment"]), rng.randint(-40, 120), "INIT", pid, datetime(2026, 6, 1) + timedelta(days=rng.randint(0, 160)), "Ledger entry"))
            _batched_insert(
                cur,
                """INSERT INTO inventory.warehouse_stock
                   (warehouse_id, product_id, quantity_on_hand, quantity_reserved, quantity_on_order, bin_location, last_counted_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                ws_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO inventory.stock_movements
                   (warehouse_id, product_id, performed_by, movement_type, quantity_change, reference_type, reference_id, movement_date, notes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                sm_rows,
            )

            po_rows = []
            poi_rows = []
            for poid in range(1, 301):
                sup_id = rng.randint(1, 45)
                wid = rng.randint(1, 6)
                od = date(2025, 6, 1) + timedelta(days=rng.randint(0, 520))
                edd = od + timedelta(days=rng.randint(5, 20))
                st = rng.choices(["Received", "Partially Received", "Approved", "Submitted", "Cancelled"], weights=[60, 12, 14, 9, 5])[0]
                rec_d = (edd + timedelta(days=rng.randint(-2, 4))) if st == "Received" else None
                sub = 0.0
                for _ in range(rng.randint(2, 5)):
                    pid = rng.randint(1, 400)
                    qty = rng.randint(20, 200)
                    uc = prod_costs[pid][0]
                    lt = round(qty * uc, 2)
                    sub += lt
                    qrec = qty if st == "Received" else (qty // 2 if st == "Partially Received" else 0)
                    poi_rows.append((poid, pid, qty, qrec, uc, lt))
                tax = round(sub * 0.07, 2)
                ship = round(rng.uniform(75, 450), 2)
                po_rows.append((sup_id, wid, rng.randint(3, 20), 10, f"PO-{2026000 + poid}", od, edd, rec_d, st, round(sub, 2), tax, ship, round(sub + tax + ship, 2)))
            _batched_insert(
                cur,
                """INSERT INTO inventory.purchase_orders
                   (supplier_id, warehouse_id, buyer_id, cost_center_id, po_number, order_date, expected_delivery_date, received_date, status, subtotal, tax_amount, shipping_cost, total_amount)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                po_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO inventory.purchase_order_items
                   (po_id, product_id, quantity_ordered, quantity_received, unit_cost, line_total)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                poi_rows,
            )
            conn.commit()

            # ----------------------------------------------------------------
            # 6. SALES SCHEMA
            # ----------------------------------------------------------------
            print("7/7 Seeding sales schema (2,500 orders, 7,500+ items, shipments, returns, invoices, payments)...")
            promo_rows = [
                ("Q1SAVE10", "Q1 Volume 10% Off", "Percentage", 10.00, 2500.00, date(2026, 1, 1), date(2026, 3, 31), True),
                ("BULK500", "$500 Off Bulk Orders", "Fixed Amount", 500.00, 10000.00, date(2026, 1, 1), date(2026, 12, 31), True),
                ("PARTNER15", "Partner Tier 15%", "Percentage", 15.00, 5000.00, date(2025, 1, 1), date(2026, 12, 31), True),
                ("FALL2026", "Fall Restock 8%", "Percentage", 8.00, 1500.00, date(2026, 9, 1), date(2026, 11, 30), True),
            ]
            _batched_insert(
                cur,
                """INSERT INTO sales.promotions
                   (promo_code, promo_name, discount_type, discount_value, min_order_amount, start_date, end_date, is_active)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                promo_rows,
            )

            ord_rows = []
            oi_rows = []
            ship_rows = []
            si_rows = []
            ret_rows = []
            inv_rows = []
            pay_rows = []

            oi_id_seq = 0
            ship_id_seq = 0
            inv_id_seq = 0

            for oid in range(1, 2501):
                cid = rng.randint(1, 300)
                od = date(2025, 1, 1) + timedelta(days=rng.randint(0, 690))
                fp_id = min(24, max(1, (od.year - 2025) * 12 + od.month))
                req_d = od + timedelta(days=rng.randint(3, 14))
                st = rng.choices(["Delivered", "Shipped", "Processing", "Confirmed", "Pending", "Cancelled", "Returned"], weights=[55, 15, 10, 7, 5, 5, 3])[0]
                sh_d = (od + timedelta(days=rng.randint(1, 5))) if st in ("Delivered", "Shipped", "Returned") else None
                wid = rng.randint(1, 6)
                promo_id = rng.randint(1, 4) if rng.random() < 0.22 else None

                sub = 0.0
                this_order_items = []
                for _ in range(rng.randint(2, 4)):
                    oi_id_seq += 1
                    pid = rng.randint(1, 400)
                    qty = rng.randint(1, 35)
                    uc, up = prod_costs[pid]
                    disc_pct = rng.choice([0.0, 0.0, 5.0, 10.0])
                    lt = round(qty * up * (1.0 - disc_pct / 100.0), 2)
                    sub += lt
                    oi_rows.append((oid, pid, qty, up, uc, disc_pct, lt))
                    this_order_items.append((oi_id_seq, pid, qty, up, lt))

                disc_amt = round(sub * 0.05, 2) if promo_id else 0.0
                tax_amt = round((sub - disc_amt) * 0.075, 2)
                ship_cost = round(rng.uniform(25.0, 220.0), 2)
                tot = round(sub - disc_amt + tax_amt + ship_cost, 2)

                ord_rows.append((
                    cid, (cid - 1) * 2 + 1, (cid - 1) * 2 + 2, rng.choice(sales_rep_ids),
                    wid, promo_id, fp_id, f"ORD-{20260000 + oid}", od, req_d, sh_d,
                    st, rng.choice(["Direct Sales", "Portal", "EDI", "Partner"]),
                    round(sub, 2), disc_amt, tax_amt, ship_cost, tot, "USD",
                ))

                if st in ("Delivered", "Shipped", "Returned"):
                    ship_id_seq += 1
                    s_status = "Delivered" if st in ("Delivered", "Returned") else "In Transit"
                    ship_rows.append((
                        oid, wid, (cid - 1) * 2 + 2, f"TRK-{9000000 + ship_id_seq}",
                        rng.choice(["FedEx", "UPS", "DHL", "Freight"]),
                        rng.choice(["Ground", "2-Day", "Overnight", "LTL Freight"]),
                        datetime.combine(sh_d, datetime.min.time()),
                        datetime.combine(sh_d + timedelta(days=3), datetime.min.time()) if s_status == "Delivered" else None,
                        s_status, ship_cost,
                    ))
                    for item_id, _, qty, _, _ in this_order_items:
                        si_rows.append((ship_id_seq, item_id, qty))

                if st == "Returned" or (st == "Delivered" and rng.random() < 0.06):
                    item_id, _, qty, up, _ = this_order_items[0]
                    r_qty = max(1, qty // 2)
                    ret_rows.append((
                        oid, item_id, cid, wid, f"RMA-{30000 + len(ret_rows) + 1}",
                        od + timedelta(days=rng.randint(7, 25)), r_qty,
                        rng.choice(["Defective", "Wrong Item", "Damaged in Transit", "No Longer Needed", "Late Delivery"]),
                        round(r_qty * up, 2), rng.choice(["Refunded", "Received", "Approved"]),
                    ))

                if st != "Cancelled":
                    inv_id_seq += 1
                    due_d = od + timedelta(days=30)
                    inv_st = rng.choices(["Paid", "Partially Paid", "Overdue", "Sent"], weights=[68, 10, 12, 10])[0]
                    paid_amt = tot if inv_st == "Paid" else (round(tot * 0.5, 2) if inv_st == "Partially Paid" else 0.0)
                    bal = round(tot - paid_amt, 2)
                    inv_rows.append((
                        oid, cid, None, fp_id, f"INV-{400000 + inv_id_seq}",
                        od, due_d, round(sub - disc_amt, 2), tax_amt, tot, paid_amt, bal, inv_st,
                    ))
                    if paid_amt > 0:
                        pay_rows.append((
                            inv_id_seq, cid, f"PAY-{700000 + len(pay_rows) + 1}",
                            od + timedelta(days=rng.randint(2, 28)), paid_amt,
                            rng.choice(["ACH", "Wire", "Credit Card", "Check"]), "Completed",
                        ))

            _batched_insert(
                cur,
                """INSERT INTO sales.orders
                   (client_id, contact_id, shipping_address_id, sales_rep_id, warehouse_id, promotion_id, fiscal_period_id,
                    order_number, order_date, required_date, shipped_date, status, order_channel, subtotal, discount_amount, tax_amount, shipping_cost, total_amount, currency)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                ord_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO sales.order_items
                   (order_id, product_id, quantity, unit_price, unit_cost, discount_pct, line_total)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                oi_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO sales.shipments
                   (order_id, warehouse_id, shipping_address_id, tracking_number, carrier, service_level, shipped_at, delivered_at, status, freight_cost)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                ship_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO sales.shipment_items (shipment_id, order_item_id, quantity_shipped) VALUES (%s,%s,%s)""",
                si_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO sales.returns
                   (order_id, order_item_id, client_id, warehouse_id, rma_number, return_date, quantity_returned, reason, refund_amount, status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                ret_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO sales.invoices
                   (order_id, client_id, contract_id, fiscal_period_id, invoice_number, invoice_date, due_date, subtotal, tax_amount, total_amount, amount_paid, balance_due, status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                inv_rows,
            )
            _batched_insert(
                cur,
                """INSERT INTO sales.payments
                   (invoice_id, client_id, payment_reference, payment_date, amount, payment_method, status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                pay_rows,
            )
            conn.commit()
            print("Done! Successfully seeded all 44 tables in enterprise_erp.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the 44-table Enterprise ERP PostgreSQL database.")
    parser.add_argument("--db-url", default=os.getenv("DATABASE_URL") or DEFAULT_DB_URL)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    seed_database(args.db_url, seed=args.seed)
