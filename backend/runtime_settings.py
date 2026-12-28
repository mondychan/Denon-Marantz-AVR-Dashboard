"""Persist operator limits without raising deployment ceilings."""
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError
from config import settings
from preferences import load_preferences, save_preferences

router=APIRouter(prefix="/api/v1/preferences")
ceilings={key:getattr(settings,key) for key in ("main_limit","zone2_limit","zone3_limit")}


class Controls(BaseModel):
    main_limit: float=Field(ge=0,le=ceilings["main_limit"])
    zone2_limit: float=Field(ge=0,le=ceilings["zone2_limit"])
    zone3_limit: float=Field(ge=0,le=ceilings["zone3_limit"])
    active_seconds: int=Field(ge=2,le=15)
    idle_seconds: int=Field(ge=15,le=120)
    preload_radio: bool


def apply(data):
    for k,v in data.model_dump().items():
        setattr(settings,k,v)


def restore(prefs):
    if "controls" in prefs:
        try:
            apply(Controls.model_validate(prefs["controls"]))
        except ValidationError:
            logging.getLogger(__name__).warning("Invalid controls. Using deployment settings")


@router.get("/controls")
async def controls():
    return {"values":{k:getattr(settings,k) for k in Controls.model_fields},"ceilings":ceilings}


@router.post("/controls")
async def update(body:Controls):
    try:
        save_preferences({**load_preferences(),"controls":body.model_dump()})
    except OSError:
        raise HTTPException(500,"Could not save dashboard settings")
    apply(body)
    return await controls()
