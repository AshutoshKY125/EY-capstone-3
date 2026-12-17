"""Generates the synthetic hospital data. A fixed seed gives the same files on every run.

    pip install faker==37.1.0 && python data/generate.py
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

OUT = Path(__file__).parent / "seed"
fake = Faker("en_IN")
Faker.seed(2026)
random.seed(2026)

DEPARTMENTS = [
    ("general_medicine", "General Medicine", "Block A"), ("cardiology", "Cardiology", "Block A"),
    ("dermatology", "Dermatology", "Block B"), ("orthopaedics", "Orthopaedics", "Block B"),
    ("paediatrics", "Paediatrics", "Block C"), ("gynaecology", "Gynaecology", "Block C"),
    ("neurology", "Neurology", "Block D"), ("ent", "Ear, Nose and Throat", "Block D"),
    ("emergency", "Emergency", "Emergency"),
]
DRUGS = [  # id, name, category, strength, unit price, stock, reorder level
    ("DR-PARA500", "Paracetamol", "analgesic", "500 mg", 2.0, 900, 200),
    ("DR-IBUP400", "Ibuprofen", "nsaid", "400 mg", 4.0, 500, 120),
    ("DR-ASPI75", "Aspirin", "antiplatelet", "75 mg", 1.5, 600, 150),
    ("DR-WARF5", "Warfarin", "anticoagulant", "5 mg", 6.0, 180, 60),
    ("DR-AMOX500", "Amoxicillin", "antibiotic", "500 mg", 8.0, 400, 100),
    ("DR-AZIT500", "Azithromycin", "antibiotic", "500 mg", 22.0, 220, 60),
    ("DR-METF500", "Metformin", "antidiabetic", "500 mg", 3.0, 700, 200),
    ("DR-ATOR20", "Atorvastatin", "statin", "20 mg", 9.0, 450, 100),
    ("DR-CLAR500", "Clarithromycin", "antibiotic", "500 mg", 28.0, 140, 40),
    ("DR-LISI10", "Lisinopril", "ace_inhibitor", "10 mg", 7.0, 320, 80),
    ("DR-SPIR25", "Spironolactone", "diuretic", "25 mg", 8.5, 160, 50),
    ("DR-SALB100", "Salbutamol inhaler", "bronchodilator", "100 mcg", 145.0, 60, 20),
    ("DR-CETI10", "Cetirizine", "antihistamine", "10 mg", 2.5, 500, 100),
    ("DR-OMEP20", "Omeprazole", "ppi", "20 mg", 5.0, 480, 120),
    ("DR-INSG100", "Insulin glargine", "insulin", "100 IU/ml", 620.0, 24, 20),
]
LAB_TESTS = [  # code, name, group, unit, low, high, critical low, critical high, price
    ("HB", "Haemoglobin", "haematology", "g/dL", 12.0, 17.0, 7.0, 20.0, 180),
    ("WBC", "White cell count", "haematology", "10^9/L", 4.0, 11.0, 2.0, 30.0, 180),
    ("PLT", "Platelet count", "haematology", "10^9/L", 150, 450, 50, 1000, 180),
    ("K", "Potassium", "chemistry", "mmol/L", 3.5, 5.1, 2.8, 6.2, 220),
    ("NA", "Sodium", "chemistry", "mmol/L", 135, 145, 120, 160, 220),
    ("GLU", "Fasting glucose", "chemistry", "mg/dL", 70, 100, 50, 400, 120),
    ("CREA", "Creatinine", "chemistry", "mg/dL", 0.6, 1.3, None, 7.4, 200),
    ("TSH", "Thyroid stimulating hormone", "endocrine", "mIU/L", 0.4, 4.0, None, None, 350),
    ("TROP", "Troponin I", "cardiac", "ng/mL", 0.0, 0.04, None, 0.4, 900),
    ("INR", "INR", "coagulation", "ratio", 0.8, 1.2, None, 5.0, 300),
]
WARDS = [  # code, name, beds, daily rate
    ("general", "General Ward", 24, 1800), ("private", "Private Ward", 12, 5200),
    ("icu", "Intensive Care Unit", 8, 12500), ("maternity", "Maternity Ward", 10, 3600),
    ("paediatric", "Paediatric Ward", 10, 2600),
]
ALLERGIES = ["penicillin", "nsaid", "sulfa", "latex", "peanut"]


def write(name: str, rows: list) -> None:
    (OUT / f"{name}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", "utf-8")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    write("departments", [dict(zip(("code", "name", "block"), d, strict=False)) for d in DEPARTMENTS])

    doctors = []
    for code, _, _ in DEPARTMENTS:
        for _ in range(2):
            number = len(doctors) + 1
            morning = number % 2 == 1
            doctors.append({
                "id": f"D-{number:02d}", "name": f"Dr. {fake.first_name()} {fake.last_name()}",
                "department": code, "qualification": random.choice(["MBBS, MD", "MBBS, MS", "MBBS, DNB"]),
                "slot_minutes": 30,
                "schedule": [{"weekday": d, "start": "09:00" if morning else "14:00",
                              "end": "13:00" if morning else "18:00"} for d in range(7)]})
    write("doctors", doctors)

    patients = []
    for number in range(1, 201):
        gender = random.choice(["female", "male"])
        first = fake.first_name_female() if gender == "female" else fake.first_name_male()
        patients.append({
            "id": f"P-{1000 + number}", "name": f"{first} {fake.last_name()}",
            "date_of_birth": str(date(2026, 1, 1) - timedelta(days=random.randint(400, 30000))),
            "gender": gender, "phone": f"+9100000{number:05d}", "email": f"patient{number}@example.com",
            "address": f"{random.randint(1, 200)}, {fake.street_name()}, {fake.city()}",
            "insurance_id": f"INS{random.randint(10**8, 10**9 - 1)}" if random.random() < 0.7 else None})
    patients[0]["insurance_id"] = "INS204518830"
    write("patients", patients)

    allergies = [{"patient_id": "P-1001", "substance": "penicillin", "severity": "severe"}]
    for p in patients[2:]:
        if random.random() < 0.25:
            allergies.append({"patient_id": p["id"], "substance": random.choice(ALLERGIES),
                              "severity": random.choice(["mild", "moderate", "severe"])})
    write("allergies", allergies)

    write("drugs", [dict(zip(("id", "name", "category", "strength", "unit_price", "stock",
                              "reorder_level"), d, strict=False)) for d in DRUGS])
    write("lab_tests", [dict(zip(("code", "name", "group", "unit", "low", "high", "critical_low",
                                  "critical_high", "price"), t, strict=False)) for t in LAB_TESTS])
    write("wards", [dict(zip(("code", "name", "beds", "daily_rate"), w, strict=False)) for w in WARDS])

    users = [{"username": f"patient{n}", "display_name": patients[n - 1]["name"], "role": "patient",
              "patient_id": patients[n - 1]["id"]} for n in range(1, 4)]
    users += [{"username": f"doctor{n}", "display_name": d["name"], "role": "doctor", "staff_id": d["id"]}
              for n, d in enumerate(doctors, 1)]
    for username, role in (("reception", "receptionist"), ("nurse", "nurse"), ("lab", "lab_technician"),
                           ("pharmacist", "pharmacist"), ("billing", "billing_officer"),
                           ("admin", "administrator"), ("sre", "sre")):
        users.append({"username": username, "display_name": fake.name(), "role": role,
                      "staff_id": f"ST-{username}"})
    write("users", users)


if __name__ == "__main__":
    main()
