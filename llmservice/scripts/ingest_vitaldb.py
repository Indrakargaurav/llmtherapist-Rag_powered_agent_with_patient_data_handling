from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from app.db.mongo import get_db

PATIENTS_CSV_PATH = Path("/data/vitaldb/patients.csv")  # TODO: set real path
VITALS_CSV_PATH = Path("/data/vitaldb/vitals.csv")  # TODO: set real path


def ingest_patients() -> None:
    db = get_db()
    patients = db["patients"]

    if not PATIENTS_CSV_PATH.exists():
        raise FileNotFoundError(f"Missing patients CSV at {PATIENTS_CSV_PATH}")

    with PATIENTS_CSV_PATH.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        docs = []
        for row in reader:
            conditions = [
                c.strip()
                for c in (row.get("conditions") or "").split(";")
                if c.strip()
            ]
            docs.append(
                {
                    "patient_id": row["patient_id"],
                    "demographics": {
                        "age": int(row["age"]) if row.get("age") else None,
                        "sex": row.get("sex"),
                    },
                    "conditions": conditions,
                }
            )
        if docs:
            patients.insert_many(docs)


def ingest_vitals() -> None:
    db = get_db()
    vitals = db["vitals"]

    if not VITALS_CSV_PATH.exists():
        raise FileNotFoundError(f"Missing vitals CSV at {VITALS_CSV_PATH}")

    with VITALS_CSV_PATH.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        docs = []
        for row in reader:
            ts_str = row.get("timestamp")
            ts = datetime.fromisoformat(ts_str) if ts_str else None
            docs.append(
                {
                    "patient_id": row["patient_id"],
                    "timestamp": ts,
                    "heart_rate": float(row["heart_rate"])
                    if row.get("heart_rate")
                    else None,
                    "systolic_bp": float(row["systolic_bp"])
                    if row.get("systolic_bp")
                    else None,
                    "diastolic_bp": float(row["diastolic_bp"])
                    if row.get("diastolic_bp")
                    else None,
                    "spo2": float(row["spo2"]) if row.get("spo2") else None,
                    "temperature": float(row["temperature"])
                    if row.get("temperature")
                    else None,
                }
            )
        if docs:
            vitals.insert_many(docs)


def main() -> None:
    ingest_patients()
    ingest_vitals()
    print("Ingested VitalDB-like data into Mongo.")


if __name__ == "__main__":
    main()

