-- Tomorrow's schedule by technician.
-- Works on PostgreSQL (and on the SQLite demo DB) with a SQLAlchemy named visit_date bind parameter.
SELECT
    t.technician_id,
    t.name AS technician_name,
    fs.slot_id,
    CASE fs.slot_id
        WHEN 'S1' THEN '09:00-11:00'
        WHEN 'S2' THEN '11:00-13:00'
        WHEN 'S3' THEN '14:00-16:00'
        WHEN 'S4' THEN '16:00-18:00'
    END AS slot_window,
    fs.visit_id,
    c.customer_id,
    c.name AS customer_name,
    c.phone,
    c.address,
    fs.status,
    fs.reason
FROM final_schedule fs
JOIN technicians t ON t.technician_id = fs.technician_id
JOIN customers c ON c.customer_id = fs.customer_id
WHERE fs.visit_date = :visit_date
ORDER BY t.name, fs.slot_id;
