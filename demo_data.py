"""بيانات تجريبية وهمية، عشان تشوفين النظام وهو شغال."""
from datetime import date, timedelta


def day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


def add_demo_data(db):
    employees = [
        ("سارة الحربي", "الموارد البشرية"), ("خالد العتيبي", "المالية"),
        ("نورة القحطاني", "التسويق"), ("فهد الشهري", "المبيعات"),
        ("ريم الزهراني", "تقنية المعلومات"),
    ]
    people = [db.execute("INSERT INTO employees (name, department, email) VALUES (?, ?, ?)",
                         (name, dept, f"employee{i}@example.com")).lastrowid
              for i, (name, dept) in enumerate(employees, 1)]

    devices = [
        ("Dell Latitude 5440", "laptop", "المكتب الرئيسي", -400, 330),
        ("HP EliteBook 840", "laptop", "المكتب الرئيسي", -720, 12),
        ("Lenovo ThinkPad T14", "laptop", "فرع جدة", -1080, -45),
        ("Dell OptiPlex 7010", "desktop", "المكتب الرئيسي", -300, 430),
        ("HP ProDesk 400", "desktop", "فرع جدة", -705, 25),
        ("Samsung 27 Monitor", "monitor", "المكتب الرئيسي", -200, 530),
        ("LG 24 Monitor", "monitor", "المستودع", -900, -170),
        ("HP LaserJet Pro", "printer", "الدور الثاني", -500, 230),
        ("Canon imageRUNNER", "printer", "المكتب الرئيسي", -724, 6),
        ("iPhone 15", "phone", "المكتب الرئيسي", -250, 115),
        ("Cisco Catalyst 1000", "network", "غرفة الخوادم", -600, 495),
        ("Dell Vostro 3500", "laptop", "المستودع", -1900, -800),
    ]
    ids = [db.execute("""INSERT INTO devices (tag, name, type, serial, location, purchase_date, warranty_end)
                         VALUES (?, ?, ?, ?, ?, ?, ?)""",
                      (f"TT-{i:04}", name, kind, f"SN-DEMO-{i:03}", place, day(bought), day(ends))).lastrowid
           for i, (name, kind, place, bought, ends) in enumerate(devices, 1)]
    db.execute("UPDATE devices SET retired = 1 WHERE id = ?", (ids[11],))

    for device, person, start, end in [
        (0, 1, -380, -95), (2, 3, -300, -20), (0, 0, -90, None), (1, 1, -60, None),
        (3, 2, -45, None), (9, 3, -30, None), (5, 4, -10, None),
    ]:
        db.execute("INSERT INTO movements (device_id, employee_id, assigned_at, returned_at) VALUES (?, ?, ?, ?)",
                   (ids[device], people[person], day(start), day(end) if end else None))

    tickets = []
    for device, issue, priority, status, start, end, fix in [
        (7, "انحشار الورق بشكل متكرر", "medium", "done", -120, -117, "تغيير بكرة السحب"),
        (0, "البطارية تفرغ بسرعة", "low", "done", -94, -91, "تركيب بطارية جديدة"),
        (2, "الشاشة تومض", "medium", "in_progress", -18, None, ""),
        (7, "الطباعة باهتة", "low", "open", -3, None, ""),
        (1, "الجهاز ما يشتغل", "high", "open", -1, None, ""),
    ]:
        tickets.append(db.execute("""INSERT INTO maintenance (device_id, issue, priority, status, opened_at, closed_at, resolution)
                      VALUES (?, ?, ?, ?, ?, ?, ?)""",
                   (ids[device], issue, priority, status, day(start), day(end) if end else None, fix)).lastrowid)

    for reporter, tag, issue, status, sent, code, reason, ticket in [
        ("سارة الحربي", "TT-0001", "البطارية تفرغ بسرعة", "accepted", -94, "B-DEMO22", "", tickets[1]),
        ("خالد العتيبي", "TT-0005", "الإنترنت بطيء", "rejected", -2, "B-DEMO33", "r_other_cause", None),
        ("نورة القحطاني", "TT-0004", "الجهاز يعلّق وما يستجيب", "new", 0, "B-DEMO44", "", None),
        ("فهد الشهري", "TT-0010", "الشاشة انكسرت", "new", 0, "B-DEMO55", "", None),
    ]:
        db.execute("""INSERT INTO alerts (reporter, tag, issue, status, sent_at, code, reason, ticket_id)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                   (reporter, tag, issue, status, day(sent), code, reason, ticket))
