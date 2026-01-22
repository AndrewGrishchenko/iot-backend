from fastapi import APIRouter, HTTPException
from typing import List, Optional
from pydantic import BaseModel
from app.models.module import Module, Device, DeviceType
from app.services.module_manager import module_manager

router = APIRouter(prefix="/api/modules", tags=["modules"])

class ModulePrefs(BaseModel):
    moduleId: str
    moduleName: str

class ModulePrefsWrapper(BaseModel):
    prefs: ModulePrefs

class DeviceCreate(BaseModel):
    id: str
    type: DeviceType
    name: str
    params: dict = {}

@router.get("", response_model=List[Module])
async def list_modules():
    return await module_manager.list_modules()

@router.get("/{module_id}", response_model=Module)
async def get_module(module_id: str):
    mod = await module_manager.get_module(module_id)
    if not mod:
        raise HTTPException(404, "Module not found")
    return mod

@router.put("/{module_id}", response_model=Module)
async def update_module(module_id: str, body: ModulePrefsWrapper):
    prefs = body.prefs

    if await module_manager.get_module(prefs.moduleId) is not None:
        raise HTTPException(403, "Module exists")

    try:
        mod = await module_manager.apply_prefs(
            old_id=module_id,
            new_id=prefs.moduleId,
            new_name=prefs.moduleName,
            prefs_payload=body.dict(),
        )
    except KeyError:
        raise HTTPException(404, "Module not found")

    return mod

@router.post("/{module_id}/devices", response_model=Module)
async def add_device(module_id: str, dev: DeviceCreate):
    try:
        mod = await module_manager.add_device(
            module_id, Device(**dev.dict())
        )
    except KeyError:
        raise HTTPException(404, "Module not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return mod

@router.delete("/{module_id}/devices/{device_id}", response_model=Module)
async def delete_device(module_id: str, device_id: str):
    try:
        mod = await module_manager.delete_device(module_id, device_id)
    except KeyError:
        raise HTTPException(404, "Module not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return mod
