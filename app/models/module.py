from pydantic import BaseModel
from typing import Dict, List, Any, Optional
from enum import Enum

class DeviceType(str, Enum):
    SERVO = "servo"
    WS2812 = "ws2812"
    DIGITAL = "digital"
    ANALOG = "analog"

class Device(BaseModel):
    id: str
    type: DeviceType
    name: str
    params: Dict[str, Any] = {}

class Module(BaseModel):
    id: str
    name: str
    ip: str
    online: bool = False
    devices: List[Device] = []
