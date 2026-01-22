import asyncio
import json
from typing import Dict, List, Optional
from fastapi import WebSocket
from sqlalchemy import select, delete
from sqlalchemy.orm import selectinload

from .ui_hub import ui_hub
from app.models.module import Module, Device, DeviceType
from app.database import async_session
from app.models.sql import ModuleDB, DeviceDB

class ModuleManager:
    def __init__(self):
        self._modules: Dict[str, Module] = {}
        self._device_ws: Dict[str, WebSocket] = {}
        self._lock = asyncio.Lock()

    async def load_from_db(self):
        async with async_session() as session:
            result = await session.execute(select(ModuleDB).options(selectinload(ModuleDB.devices)))
            db_modules = result.scalars().all()

            async with self._lock:
                for db_mod in db_modules:
                    devices_list = []
                    for db_dev in db_mod.devices:
                        devices_list.append(Device(
                            id=db_dev.id,
                            type=db_dev.type,
                            name=db_dev.name,
                            params=db_dev.params or {}
                        ))
                    
                    mod = Module(
                        id=db_mod.id,
                        name=db_mod.name,
                        ip=db_mod.ip,
                        online=False,
                        devices=devices_list
                    )
                    self._modules[mod.id] = mod
            print(f"Loaded {len(self._modules)} modules from DB")

    async def list_modules(self) -> List[Module]:
        async with self._lock:
            return list(self._modules.values())

    async def get_module(self, module_id: str) -> Optional[Module]:
        async with self._lock:
            return self._modules.get(module_id)

    async def get_module_ws(self, module_id: str) -> Optional[WebSocket]:
        return self._device_ws.get(module_id)

    async def upsert_module(
        self, module_id: str, name: str, ip: str, ws: Optional[WebSocket] = None
    ) -> Module:
        async with self._lock:
            mod = self._modules.get(module_id)
            if not mod:
                mod = Module(id=module_id, name=name, ip=ip, online=ws is not None, devices=[])
            else:
                mod = mod.copy(update={"name": name, "ip": ip, "online": ws is not None})
            
            self._modules[module_id] = mod
            if ws:
                self._device_ws[module_id] = ws

        async with async_session() as session:
            db_mod = await session.get(ModuleDB, module_id)
            if not db_mod:
                db_mod = ModuleDB(id=module_id, name=name, ip=ip)
                session.add(db_mod)
            else:
                db_mod.name = name
                db_mod.ip = ip
            await session.commit()

        await ui_hub.broadcast({"type": "module_updated", "module": mod.dict()})
        return mod

    async def set_offline(self, module_id: str):
        async with self._lock:
            mod = self._modules.get(module_id)
            if not mod:
                return
            mod = mod.copy(update={"online": False})
            self._modules[module_id] = mod
            self._device_ws.pop(module_id, None)
        await ui_hub.broadcast({"type": "module_updated", "module": mod.dict()})

    async def apply_prefs(self, old_id: str, new_id: str, new_name: str, prefs_payload: dict) -> Module:
        async with self._lock:
            old_mod = self._modules.get(old_id)
            if not old_mod:
                raise KeyError("module not found")

            ws = self._device_ws.pop(old_id, None)
            new_mod = Module(
                id=new_id,
                name=new_name,
                ip=old_mod.ip,
                online=old_mod.online,
                devices=list(old_mod.devices),
            )
            self._modules.pop(old_id, None)
            self._modules[new_id] = new_mod
            if ws:
                self._device_ws[new_id] = ws

        async with async_session() as session:
            old_db_mod = await session.get(ModuleDB, old_id)
            if old_db_mod:
                await session.delete(old_db_mod)
            
            new_db_mod = ModuleDB(id=new_id, name=new_name, ip=new_mod.ip)
            session.add(new_db_mod)
            
            for dev in new_mod.devices:
                session.add(DeviceDB(
                    id=dev.id,
                    module_id=new_id,
                    type=dev.type,
                    name=dev.name,
                    params=dev.params
                ))
            await session.commit()

        if ws:
            await ws.send_text(json.dumps(prefs_payload))

        await ui_hub.broadcast({"type": "module_updated", "module": new_mod.dict()})
        return new_mod

    async def add_device(self, module_id: str, dev: Device) -> Module:
        async with self._lock:
            mod = self._modules.get(module_id)
            if not mod:
                raise KeyError("module not found")
            if any(d.id == dev.id for d in mod.devices):
                raise ValueError("device exists")

            devices = list(mod.devices) + [dev]
            mod = mod.copy(update={"devices": devices})
            self._modules[module_id] = mod

        async with async_session() as session:
            db_dev = DeviceDB(
                id=dev.id,
                module_id=module_id,
                type=dev.type,
                name=dev.name,
                params=dev.params
            )
            session.add(db_dev)
            await session.commit()

        await self.push_full_config_to_device(module_id)
        await ui_hub.broadcast({"type": "module_updated", "module": mod.dict()})
        return mod

    async def delete_device(self, module_id: str, device_id: str) -> Module:
        async with self._lock:
            mod = self._modules.get(module_id)
            if not mod:
                raise KeyError("module not found")

            if not any(d.id == device_id for d in mod.devices):
                 raise ValueError("device not found")

            mod = mod.copy(update={"devices": [d for d in mod.devices if d.id != device_id]})
            self._modules[module_id] = mod

        async with async_session() as session:
            await session.execute(delete(DeviceDB).where(DeviceDB.id == device_id, DeviceDB.module_id == module_id))
            await session.commit()

        await ui_hub.broadcast({"type": "module_updated", "module": mod.dict()})
        await self.push_full_config_to_device(module_id)
        return mod
    
    async def push_full_config_to_device(self, module_id: str):
        async with self._lock:
            ws = self._device_ws.get(module_id)
            mod = self._modules.get(module_id)
        if not ws or not mod:
            return
        payload = {"devices": [d.dict() for d in mod.devices]}
        await ws.send_text(json.dumps(payload))

    async def update_led_strip(self, module_id: str, led_data: List[Dict[str, int]]):
        async with self._lock:
            mod = self._modules.get(module_id)
            if mod:
                 for device in mod.devices:
                    if device.type == DeviceType.WS2812:
                        device.params["colors"] = led_data
                        
                        async with async_session() as session:
                            db_dev = await session.get(DeviceDB, device.id)
                            if db_dev:
                                db_dev.params = device.params
                                from sqlalchemy.orm.attributes import flag_modified
                                flag_modified(db_dev, "params")
                                await session.commit()
            
            await ui_hub.broadcast({"type": "module_updated", "module": mod.dict()})
            await self.push_full_config_to_device(module_id)

    async def update_servo(self, module_id: str, servo_data: Dict[str, int]):
         async with self._lock:
            mod = self._modules.get(module_id)
            if mod:
                for device in mod.devices:
                    if device.type == DeviceType.SERVO and device.params.get("id") == servo_data["id"]:
                        device.params["angle"] = servo_data["angle"]
                        
                        async with async_session() as session:
                            db_dev = await session.get(DeviceDB, device.id)
                            if db_dev:
                                db_dev.params = device.params
                                from sqlalchemy.orm.attributes import flag_modified
                                flag_modified(db_dev, "params")
                                await session.commit()
                        break
            
            await ui_hub.broadcast({"type": "module_updated", "module": mod.dict()})
            await self.push_full_config_to_device(module_id)

module_manager = ModuleManager()