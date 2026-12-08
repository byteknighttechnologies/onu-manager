from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from app.database import Base

class CalixChassis(Base):
    __tablename__ = "calix_chassis"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(64), unique=True, index=True, nullable=False)
    host = Column(String(128), unique=True, nullable=False)
    last_sync = Column(DateTime, nullable=True)

    onts = relationship("CalixONT", back_populates="chassis", cascade="all, delete-orphan")
    alarm_logs = relationship("CalixAlarmLog", back_populates="chassis", cascade="all, delete-orphan")
    event_logs = relationship("CalixEventLog", back_populates="chassis", cascade="all, delete-orphan")

class CalixONT(Base):
    __tablename__ = "calix_onts"

    id = Column(Integer, primary_key=True, index=True)
    chassis_id = Column(Integer, ForeignKey("calix_chassis.id"), index=True, nullable=False)
    ont_id = Column(String(64), index=True, nullable=False)
    sn = Column(String(64), index=True, nullable=False)
    model = Column(String(64), nullable=True)
    status = Column(String(32), nullable=True)
    desc = Column(String(128), nullable=True)

    chassis = relationship("CalixChassis", back_populates="onts")

class CalixAlarmLog(Base):
    __tablename__ = "calix_alarm_logs"

    id = Column(Integer, primary_key=True, index=True)
    chassis_id = Column(Integer, ForeignKey("calix_chassis.id"), index=True, nullable=False)
    seq = Column(String(32), index=True)
    occurred_time = Column(DateTime, index=True)
    target = Column(String(128), index=True)
    description = Column(Text)
    state = Column(String(32))
    raw_text = Column(Text, nullable=True)

    chassis = relationship("CalixChassis", back_populates="alarm_logs")

class CalixEventLog(Base):
    __tablename__ = "calix_event_logs"

    id = Column(Integer, primary_key=True, index=True)
    chassis_id = Column(Integer, ForeignKey("calix_chassis.id"), index=True, nullable=False)
    seq = Column(String(32), index=True)
    event_time = Column(DateTime, index=True)
    target = Column(String(128), index=True)
    details = Column(Text)
    raw_text = Column(Text, nullable=True)

    chassis = relationship("CalixChassis", back_populates="event_logs")
