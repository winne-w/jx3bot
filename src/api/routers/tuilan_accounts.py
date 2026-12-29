"""Optional single-agent monitor. Register only behind a trusted TLS endpoint."""
import os
import secrets
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Response

from src.api.response import success_response
from src.services.jx3.tuilan_account_service import read_health

router = APIRouter(prefix="/api/jjc/accounts", include_in_schema=False)


def _serve(response, authorization, heartbeat):
    key = os.environ.get("JJC_HEALTH_KEY", "")
    if len(key) < 32 or not key.isascii():
        raise HTTPException(status_code=404)
    if not authorization or not secrets.compare_digest(
            authorization.encode(), ("Bearer " + key).encode()):
        raise HTTPException(status_code=401)
    response.headers["Cache-Control"] = "no-store"
    try:
        import config
        from pymongo import MongoClient
        with MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=2500,
                         socketTimeoutMS=3000) as client:
            allowed = set(os.environ.get("JJC_HEALTH_IDS", "01,02").split(","))
            return success_response(read_health(client.get_default_database(), heartbeat,
                                                legacy=bool(getattr(config, "TICKET", None)),
                                                allowed=allowed))
    except Exception:
        raise HTTPException(status_code=503, detail="health unavailable") from None


@router.get("/status")
def status(response: Response, authorization: Optional[str] = Header(None)):
    return _serve(response, authorization, False)


@router.post("/heartbeat")
def heartbeat(response: Response, authorization: Optional[str] = Header(None)):
    return _serve(response, authorization, True)
