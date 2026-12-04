from src.reports import (
    delete_report,
    get_all_reports,
    load_custom_reports,
    save_custom_report,
    update_report,
)


def test_categorized_custom_reports_and_edit_delete(tmp_path):
    custom_path = tmp_path / "saved_queries.json"
    save_custom_report("Monthly Payroll", "SELECT * FROM payroll.payroll_runs", category="Monthly Reports", path=custom_path)

    all_reps = get_all_reports(path=custom_path)
    assert "Monthly Reports" in all_reps
    assert "Monthly Payroll" in all_reps["Monthly Reports"]

    # Rename and move to another new category
    update_report(
        "Monthly Reports",
        "Monthly Payroll",
        "Executive Summaries",
        "2026 Payroll Runs",
        "SELECT run_code FROM payroll.payroll_runs",
        path=custom_path,
    )
    all_reps = get_all_reports(path=custom_path)
    assert "Monthly Reports" not in all_reps
    assert "2026 Payroll Runs" in all_reps["Executive Summaries"]
    assert "2026 Payroll Runs" in load_custom_reports(path=custom_path)

    assert delete_report("Executive Summaries", "2026 Payroll Runs", path=custom_path) is True
    assert "Executive Summaries" not in get_all_reports(path=custom_path)
