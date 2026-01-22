from sqlalchemy import Column, String, ForeignKey, JSON
from sqlalchemy.orm import relationship
from app.database import Base

class ModuleDB(Base):
    __tablename__ = "modules"

    id = Column(String, primary_key=True, index=True)
    name = Column(String)
    ip = Column(String)

    devices = relationship("DeviceDB", back_populates="module", cascade="all, delete-orphan", lazy="selectin")

class DeviceDB(Base):
    __tablename__ = "devices"

    id = Column(String, primary_key=True, index=True)
    module_id = Column(String, ForeignKey("modules.id"))
    type = Column(String)
    name = Column(String)
    params = Column(JSON, default={})

    module = relationship("ModuleDB", back_populates="devices")