from fastapi import APIRouter, HTTPException

from app.db.mongo import get_db
from app.models.schemas import PatientInfo

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("/{patient_id}", response_model=PatientInfo)
def get_patient(patient_id: str) -> PatientInfo:
    """Basic patient info endpoint."""

    db = get_db()
    doc = db["patients"].find_one({"patient_id": patient_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Patient not found")

    return PatientInfo(
        patient_id=doc.get("patient_id", patient_id),
        demographics=doc.get("demographics", {}),
        conditions=doc.get("conditions", []),
    )

