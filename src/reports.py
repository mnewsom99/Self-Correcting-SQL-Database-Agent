SAVED_REPORTS = {
    "Offender Stats": {
        "How many offenders are under active supervision?": "SELECT COUNT(*) as active_offenders FROM offenders WHERE supervision_status = 'Active';",
        "What is the average risk assessment score of all offenders?": "SELECT AVG(total_score) as average_risk_score FROM risk_assessments;",
        "Show the count of offenders grouped by their current status.": "SELECT supervision_status as status, COUNT(*) as offender_count FROM offenders GROUP BY supervision_status;",
        "List the top 5 most common case plan needs among offenders.": "SELECT problem_need as need, COUNT(*) as count FROM case_plan_needs GROUP BY problem_need ORDER BY count DESC LIMIT 5;"
    },
    "Office Stats": {
        "How many parole officers are in each office location?": "SELECT l.name as office_location, COUNT(o.officer_id) as officer_count FROM officers o JOIN locations l ON o.location_id = l.location_id GROUP BY l.name;",
        "Which office has the highest total number of supervision episodes?": "SELECT l.name as office, COUNT(e.episode_id) as total_episodes FROM supervision_episodes e JOIN officers o ON e.assigned_officer_id = o.officer_id JOIN locations l ON o.location_id = l.location_id GROUP BY l.name ORDER BY total_episodes DESC LIMIT 1;",
        "Show the total number of supervised offenders by region.": "SELECT t.region_name as region, COUNT(DISTINCT e.offender_id) as total_offenders FROM supervision_episodes e JOIN territory_officers toff ON e.assigned_officer_id = toff.officer_id JOIN territories t ON toff.zip_code = t.zip_code GROUP BY t.region_name;",
        "List the contact information for all regional offices.": "SELECT name as office_name, phone, address FROM locations;"
    },
    "Past Due Actions": {
        "Which offenders have missed their appointments?": "SELECT o.first_name || ' ' || o.last_name as offender_name, a.date_time FROM appointments a JOIN offenders o ON a.offender_id = o.offender_id WHERE a.status = 'Missed';",
        "List all tasks that are currently overdue by assigned officer.": "SELECT o.last_name as officer, t.title as task, t.due_date FROM tasks t JOIN officers o ON t.assigned_officer_id = o.officer_id WHERE t.status != 'Completed' AND t.due_date < CURRENT_DATE;",
        "Show offenders with highest fee balances.": "SELECT o.first_name || ' ' || o.last_name as name, f.balance FROM fee_balances f JOIN offenders o ON f.offender_id = o.offender_id ORDER BY f.balance DESC LIMIT 10;",
        "Which active cases have no risk assessments?": "SELECT o.first_name, o.last_name, o.badge_id FROM offenders o LEFT JOIN risk_assessments r ON o.offender_id = r.offender_id WHERE r.assessment_id IS NULL AND o.supervision_status = 'Active';"
    }
}
