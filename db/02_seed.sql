-- Everyone and everything here is fictional.
INSERT INTO employees
    (id, name, role, title, department, location, manager_id, email, phone, bank_account, national_id)
VALUES
    ('E001', 'Meera Nair',   'hr',       'HR Lead',             'People',      'Bengaluru', NULL,   'meera.nair@example.com',   '+91 90000 00001', '000000000001', '0000 0000 0001'),
    ('E101', 'Arjun Rao',    'manager',  'Engineering Manager', 'Engineering', 'Bengaluru', 'E001', 'arjun.rao@example.com',    '+91 90000 00101', '000000000101', '0000 0000 0101'),
    ('E102', 'Priya Shah',   'employee', 'Software Engineer',   'Engineering', 'Bengaluru', 'E101', 'priya.shah@example.com',   '+91 90000 00102', '000000000102', '0000 0000 0102'),
    ('E103', 'Kabir Singh',  'employee', 'QA Engineer',         'Engineering', 'Delhi',     'E101', 'kabir.singh@example.com',  '+91 90000 00103', '000000000103', '0000 0000 0103'),
    ('E201', 'Sara Thomas',  'manager',  'Sales Manager',       'Sales',       'Delhi',     'E001', 'sara.thomas@example.com',  '+91 90000 00201', '000000000201', '0000 0000 0201'),
    ('E205', 'Rohan Mehta',  'employee', 'Account Executive',   'Sales',       'Delhi',     'E201', 'rohan.mehta@example.com',  '+91 90000 00205', '000000000205', '0000 0000 0205');

INSERT INTO leave_balances (employee_id, leave_type, entitled_days, used_days) VALUES
    ('E001', 'annual', 24, 6),  ('E001', 'sick', 12, 1), ('E001', 'casual', 6, 2),
    ('E101', 'annual', 24, 15), ('E101', 'sick', 12, 0), ('E101', 'casual', 6, 3),
    ('E102', 'annual', 24, 11), ('E102', 'sick', 12, 2), ('E102', 'casual', 6, 1),
    ('E103', 'annual', 24, 20), ('E103', 'sick', 12, 5), ('E103', 'casual', 6, 6),
    ('E201', 'annual', 24, 9),  ('E201', 'sick', 12, 3), ('E201', 'casual', 6, 0),
    ('E205', 'annual', 24, 17), ('E205', 'sick', 12, 4), ('E205', 'casual', 6, 2);

INSERT INTO assets (tag, employee_id, asset_type, model, assigned_on) VALUES
    ('LT-0001', 'E001', 'laptop',  'ThinkPad T14',  '2025-01-10'),
    ('LT-0101', 'E101', 'laptop',  'MacBook Pro 14', '2025-03-04'),
    ('LT-0102', 'E102', 'laptop',  'MacBook Pro 14', '2025-06-16'),
    ('MN-0102', 'E102', 'monitor', 'Dell U2723QE',  '2025-06-16'),
    ('LT-0103', 'E103', 'laptop',  'ThinkPad T14',  '2025-08-01'),
    ('LT-0201', 'E201', 'laptop',  'ThinkPad X1',   '2025-02-12'),
    ('LT-0205', 'E205', 'laptop',  'ThinkPad X1',   '2025-09-22'),
    ('PH-0205', 'E205', 'phone',   'Pixel 9a',      '2025-09-22');
