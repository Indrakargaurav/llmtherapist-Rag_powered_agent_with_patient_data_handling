from datetime import datetime, timedelta

from app.db.mongo import get_db


def seed() -> None:
    db = get_db()
    patients = db["patients"]
    vitals = db["vitals"]

    patients.delete_many({})
    vitals.delete_many({})

    patient_doc = {
        "patient_id": "P001",
        "demographics": {
            "age": 35,
            "sex": "female",
        },
        "conditions": ["generalized anxiety disorder"],
    }
    patients.insert_one(patient_doc)

    now = datetime.utcnow()
    for i in range(10):
        t = now - timedelta(minutes=10 * (9 - i))
        vitals.insert_one(
            {
                "patient_id": "P001",
                "timestamp": t,
                "heart_rate": 70 + i,
                "systolic_bp": 120 + i,
                "diastolic_bp": 80 + i // 2,
                "spo2": 98 - (i // 3),
                "temperature": 36.8 + 0.05 * i,
            }
        )

    print("Seeded synthetic patient P001 with vitals history.")


if __name__ == "__main__":
    seed()

