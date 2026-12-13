
"""
THREATPLATFORM - Investigation Routes

Handles CSV uploads, threat analysis, investigation history,
investigation details and investigation deletion.
"""

import io
from pathlib import Path

import numpy as np
import pandas as pd

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from db import get_db
from models import Investigation, Flow
from services.predictor import predictor, BENIGN
from services.pipeline import clean


router = APIRouter(tags=["Investigations"])

MAX_UPLOAD_SIZE = 50 * 1024 * 1024
MAX_ROWS = 20000
MAX_BENIGN_RECORDS = 200


def risk_level(score: float) -> str:
    if score >= 80:
        return "Critical"
    if score >= 60:
        return "High"
    if score >= 35:
        return "Medium"
    if score > 0:
        return "Low"
    return "No Risk"


def serialize_investigation(inv: Investigation) -> dict:
    return {
        "id": inv.id,
        "filename": inv.filename,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "total_flows": inv.total_flows or 0,
        "malicious_count": inv.malicious_count or 0,
        "risk_score": inv.risk_score or 0.0,
        "breakdown": inv.breakdown or {},
        "analysis_summary": inv.analysis_summary or {},
    }


async def read_uploaded_csv(file: UploadFile) -> pd.DataFrame:
    filename = Path(file.filename or "").name

    if not filename or Path(filename).suffix.lower() != ".csv":
        raise HTTPException(400, "Only CSV files are supported.")

    content = await file.read(MAX_UPLOAD_SIZE + 1)

    if not content:
        raise HTTPException(400, "The uploaded CSV file is empty.")

    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(413, "The uploaded file exceeds 50 MB.")

    try:
        df = pd.read_csv(
            io.BytesIO(content),
            nrows=MAX_ROWS + 1,
            low_memory=False,
        )
    except pd.errors.EmptyDataError:
        raise HTTPException(400, "The CSV contains no data.")
    except pd.errors.ParserError as exc:
        raise HTTPException(400, f"Invalid CSV format: {exc}")
    except UnicodeDecodeError:
        raise HTTPException(400, "Please upload a UTF-8 encoded CSV file.")

    if df.empty:
        raise HTTPException(400, "The CSV contains no data rows.")

    if len(df) > MAX_ROWS:
        raise HTTPException(413, "Maximum upload is 20,000 rows; split the file first.")
    try:
        df = clean(df)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    return df


@router.post("/investigations", status_code=201)
async def create_investigation(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload a CSV file and analyse its network traffic."""

    try:
        filename = Path(file.filename or "").name

        if not filename or Path(filename).suffix.lower() != ".csv":
            raise HTTPException(400, "Only CSV files are supported.")

        df = await read_uploaded_csv(file)

        if predictor.model is None:
            raise HTTPException(503, "The machine learning model is not loaded.")

        try:
            labels, confidence = await run_in_threadpool(
                predictor.predict,
                df,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc))

        labels = np.asarray(labels)
        confidence = np.asarray(confidence)

        total_flows = len(labels)

        if total_flows == 0 or len(confidence) != total_flows:
            raise HTTPException(400, "The dataset could not be analysed.")

        malicious_mask = labels != BENIGN
        malicious_count = int(np.count_nonzero(malicious_mask))

        risk_score = round(
            malicious_count / total_flows * 100,
            2,
        )

        breakdown = {
            str(label): int(count)
            for label, count in pd.Series(labels).value_counts().items()
        }

        numeric = df[predictor.features].apply(pd.to_numeric, errors="raise")
        probability = await run_in_threadpool(predictor.model.predict_proba, numeric)
        normal_index = predictor.classes.index(BENIGN)
        flow_scores = 100 * (1 - probability[:, normal_index])
        risk_counts = pd.Series([risk_level(float(v)) for v in flow_scores]).value_counts().to_dict()
        measured = numeric.assign(Category=labels).groupby('Category').mean()
        feature_means = measured.astype(object).where(pd.notna(measured), None).to_dict('index')
        analysis_summary = {'risk_distribution': risk_counts,
                            'risk_method': 'Flow triage score = 100 × (1 − model probability of Normal Traffic). Uncalibrated heuristic, not incident severity.',
                            'feature_means': feature_means,
                            'model_name': predictor.model_name,
                            'model_version': predictor.metadata.get('model_version')}
        investigation = Investigation(
            filename=filename,
            total_flows=total_flows,
            malicious_count=malicious_count,
            risk_score=risk_score,
            breakdown=breakdown,
            analysis_summary=analysis_summary,
        )

        db.add(investigation)
        db.flush()

        selected_indices = np.arange(total_flows)

        numeric_features = df[predictor.features].apply(pd.to_numeric, errors="coerce")
        feature_records = numeric_features.astype(object).where(pd.notna(numeric_features), None).to_dict("records")
        flows = [
            Flow(
                investigation_id=investigation.id,
                row=int(index),
                features=feature_records[index],
                model_version=predictor.metadata.get("model_version"),
                prediction=str(labels[index]),
                confidence=round(float(confidence[index]), 4),
            )
            for index in selected_indices
        ]

        db.add_all(flows)
        db.commit()
        db.refresh(investigation)

        result = serialize_investigation(investigation)
        result["stored_flow_records"] = len(flows)
        result["message"] = "Dataset analysed successfully."

        return result

    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(500, f"Investigation failed: {str(exc)}")
    finally:
        await file.close()


@router.get("/investigations")
def list_investigations(db: Session = Depends(get_db)):
    """Return complete investigation summaries for aggregate dashboards."""

    records = (
        db.query(Investigation)
        .order_by(Investigation.created_at.desc())
        .all()
    )

    return [serialize_investigation(record) for record in records]


@router.get("/investigations/{inv_id}")
def get_investigation(
    inv_id: int,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    category: str = "",
    db: Session = Depends(get_db),
):
    """Return an investigation and its stored flow predictions."""

    investigation = db.get(Investigation, inv_id)

    if investigation is None:
        raise HTTPException(404, "Investigation not found.")

    query = db.query(Flow).filter(Flow.investigation_id == inv_id)
    if category:
        query = query.filter(Flow.prediction == category)
    count = query.count()
    flows = query.order_by(Flow.row.asc()).offset(offset).limit(limit).all()

    return {
        "investigation": serialize_investigation(investigation),
        "filtered_count": count,
        "offset": offset,
        "limit": limit,
        "flows": [
            {
                "row": flow.row,
                "id": flow.id,
                "features": flow.features,
                "model_version": flow.model_version,
                "prediction": flow.prediction,
                "confidence": flow.confidence,
            }
            for flow in flows
        ],
    }


@router.delete("/investigations/{inv_id}")
def delete_investigation(
    inv_id: int,
    db: Session = Depends(get_db),
):
    """Delete an investigation and its related flow records."""

    investigation = db.get(Investigation, inv_id)

    if investigation is None:
        raise HTTPException(404, "Investigation not found.")

    try:
        db.delete(investigation)
        db.commit()

        return {
            "success": True,
            "message": "Investigation deleted successfully.",
            "investigation_id": inv_id,
        }
    except Exception as exc:
        db.rollback()
        raise HTTPException(500, f"Deletion failed: {str(exc)}")

@router.get('/investigations/{inv_id}/flows/{flow_id}/explanation')
def flow_explanation(inv_id: int, flow_id: int, db: Session = Depends(get_db)):
    flow=db.get(Flow,flow_id)
    if flow is None or flow.investigation_id!=inv_id:
        raise HTTPException(404,'Flow not found')
    if not flow.features:
        raise HTTPException(409,'This legacy flow has no stored features. Re-upload the original CSV to explain it.')
    from ml.shap_analysis import explain_record
    result=explain_record(flow.features)
    result['stored_prediction']=flow.prediction
    result['recomputed_with_current_model']=flow.model_version!=predictor.metadata.get('model_version')
    return result

@router.get('/investigations/{inv_id}/export')
def export_flows(inv_id: int, db: Session = Depends(get_db)):
    from fastapi.responses import Response
    if db.get(Investigation,inv_id) is None:
        raise HTTPException(404,'Investigation not found')
    flows=db.query(Flow).filter(Flow.investigation_id==inv_id).order_by(Flow.row).all()
    data=pd.DataFrame([{'Row':f.row,'Prediction':f.prediction,'Confidence':f.confidence,**(f.features or {})} for f in flows])
    return Response(data.to_csv(index=False),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="investigation_{inv_id}.csv"'})
