"""
Database setup using SQLAlchemy + SQLite.
(To use PostgreSQL later, just change DATABASE_URL below.)

Tables: users (login accounts), asha_villages (which villages an ASHA worker covers),
villages, health_reports, water_readings, alerts, tasks.
"""

from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
import datetime

DATABASE_URL = "sqlite:///./health_surveillance.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    """A login account. Roles: admin, asha, official, governance, villager."""
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    email = Column(String, unique=True, index=True)
    password_hash = Column(String)
    role = Column(String, index=True)
    phone = Column(String, nullable=True)
    district = Column(String, nullable=True)
    village_id = Column(Integer, nullable=True)        # villagers: the village they belong to
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class AshaVillage(Base):
    """Which villages an ASHA worker is responsible for."""
    __tablename__ = "asha_villages"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, index=True)
    village_id = Column(Integer, index=True)


class Village(Base):
    __tablename__ = "villages"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    district = Column(String)
    population = Column(Integer, default=1000)
    latitude = Column(Float, nullable=True)            # for the dashboard map
    longitude = Column(Float, nullable=True)


class HealthReport(Base):
    """A report by an ASHA worker (auto-verified) or a villager (pending until an ASHA worker verifies)."""
    __tablename__ = "health_reports"
    id = Column(Integer, primary_key=True, index=True)
    village_id = Column(Integer, index=True)
    reported_by = Column(String)
    reporter_user_id = Column(Integer, nullable=True, index=True)
    symptom = Column(String)
    num_cases = Column(Integer)
    date = Column(DateTime, default=datetime.datetime.utcnow)
    source = Column(String, default="asha")                    # "villager" or "asha"
    status = Column(String, default="verified", index=True)    # pending / verified / rejected
    reporter_phone = Column(String, nullable=True)
    description = Column(String, nullable=True)
    verified_by = Column(String, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    remarks = Column(String, nullable=True)


class WaterReading(Base):
    __tablename__ = "water_readings"
    id = Column(Integer, primary_key=True, index=True)
    village_id = Column(Integer, index=True)
    turbidity = Column(Float)      # NTU, safe < 5
    ph = Column(Float)             # safe 6.5-8.5
    tds = Column(Float)            # ppm, safe < 500
    date = Column(DateTime, default=datetime.datetime.utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True, index=True)
    village_id = Column(Integer, index=True)
    risk_level = Column(String)
    risk_score = Column(Float)
    message = Column(String)
    date = Column(DateTime, default=datetime.datetime.utcnow)


class Task(Base):
    """Work allotted by a district official to an ASHA worker for one village."""
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True, index=True)
    village_id = Column(Integer, index=True)
    assignee_id = Column(Integer, index=True)       # users.id of the ASHA worker
    task_type = Column(String)
    description = Column(String, nullable=True)
    priority = Column(String, default="MEDIUM")
    status = Column(String, default="assigned", index=True)   # assigned / in_progress / completed
    assigned_by = Column(String, default="District Official")
    assigned_at = Column(DateTime, default=datetime.datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    completion_note = Column(String, nullable=True)


def init_db():
    insp = inspect(engine)
    # An older version of this project used a different schema (no login). Fail with a clear message.
    if insp.has_table("tasks") and "official_id" in {c["name"] for c in insp.get_columns("tasks")}:
        raise RuntimeError(
            "Old database detected (from the version without login). "
            "Stop the server, delete health_surveillance.db, and start again."
        )
    Base.metadata.create_all(bind=engine)
    # older databases do not have the map columns yet: add them
    cols = {c["name"] for c in inspect(engine).get_columns("villages")}
    with engine.begin() as conn:
        for col in ("latitude", "longitude"):
            if col not in cols:
                conn.execute(text(f"ALTER TABLE villages ADD COLUMN {col} FLOAT"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()