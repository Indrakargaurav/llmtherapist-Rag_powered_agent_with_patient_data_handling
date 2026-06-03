"""
Mongo retriever MCP — tools for patient data from MongoDB.
Used by the Retriever Agent (Function Selector).
"""
from __future__ import annotations

from fastmcp import FastMCP

try:
    from llmmcp.patient_tools import get_patient_summary as _get_patient_summary
    from llmmcp.patient_tools import get_recent_vitals as _get_recent_vitals
    from llmmcp.patient_tools import ingest_patient_files as _ingest_patient_files
except ImportError:
    from patient_tools import get_patient_summary as _get_patient_summary
    from patient_tools import get_recent_vitals as _get_recent_vitals
    from patient_tools import ingest_patient_files as _ingest_patient_files

mcp = FastMCP(name="patient-mcp")


@mcp.tool
def get_patient_summary(patient_id: str):
    """Get basic patient demographics, conditions, and latest vitals."""
    return _get_patient_summary(patient_id)


@mcp.tool
def get_recent_vitals(patient_id: str, window_hours: int = 6):
    """Get a time-windowed series of vitals for a patient."""
    return _get_recent_vitals(patient_id, window_hours)


@mcp.tool
def ingest_patient_files(patient_id: str, patient_name: str, files: list):
    """
    Ingest files (and zip archives) into MongoDB for a patient.
    patient_id and patient_name are required. files: list of {filename: str, content_base64: str}.
    """
    return _ingest_patient_files(patient_id, patient_name, files)


if __name__ == "__main__":
    mcp.run()
