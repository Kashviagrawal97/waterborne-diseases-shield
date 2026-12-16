from typing import List, Literal, Optional
from pydantic import BaseModel, Field

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
PHONE_PATTERN = r"^\d{10}$"     # exactly 10 digits
Symptom = Literal["diarrhoea", "vomiting", "fever", "jaundice", "other"]
TaskType = Literal["water_testing", "chlorination", "ors_distribution",
                   "awareness_campaign", "medical_camp", "source_repair", "other"]


# ---------- login / accounts ----------
class LoginIn(BaseModel):
    email: str = Field(pattern=EMAIL_PATTERN, max_length=120)
    password: str = Field(min_length=1, max_length=100)


class RegisterIn(BaseModel):
    """Self-registration: villagers only."""
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(pattern=EMAIL_PATTERN, max_length=120)
    password: str = Field(min_length=6, max_length=100)
    phone: str = Field(pattern=PHONE_PATTERN)
    village_id: int


class UserCreateIn(BaseModel):
    """Created by the admin: ASHA workers, district officials, governance members."""
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(pattern=EMAIL_PATTERN, max_length=120)
    password: str = Field(min_length=6, max_length=100)
    role: Literal["asha", "official", "governance"]
    phone: str = Field(pattern=PHONE_PATTERN)
    district: Optional[str] = Field(default=None, max_length=80)
    village_ids: List[int] = []          # ASHA workers: villages they cover


class PasswordChangeIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=100)
    new_password: str = Field(min_length=6, max_length=100)


class UserUpdateIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    email: Optional[str] = Field(default=None, pattern=EMAIL_PATTERN, max_length=120)
    phone: Optional[str] = Field(default=None, pattern=PHONE_PATTERN)
    district: Optional[str] = Field(default=None, max_length=80)
    village_id: Optional[int] = None     # villagers only
    is_active: Optional[bool] = None
    village_ids: Optional[List[int]] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=100)


# ---------- villages, reports, water ----------
class VillageIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    district: str = Field(min_length=2, max_length=80)
    population: int = Field(default=1000, ge=1)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)


class HealthReportIn(BaseModel):
    """From an ASHA worker. Counted immediately (auto-verified)."""
    village_id: int
    symptom: Symptom
    num_cases: int = Field(ge=1, le=1000)


class VillagerReportIn(BaseModel):
    """From a logged-in villager. Pending until an ASHA worker verifies it."""
    symptom: Symptom
    num_cases: int = Field(ge=1, le=200)
    description: Optional[str] = Field(default=None, max_length=300)


class ReviewIn(BaseModel):
    action: Literal["verify", "reject"]
    num_cases: Optional[int] = Field(default=None, ge=1, le=1000)
    remarks: Optional[str] = Field(default=None, max_length=200)


class WaterReadingIn(BaseModel):
    village_id: int
    turbidity: float = Field(ge=0)
    ph: float = Field(ge=0, le=14)
    tds: float = Field(ge=0)


class RiskResponse(BaseModel):
    village_id: int
    risk_level: str
    risk_score: float
    message: str


# ---------- work ----------
class TaskIn(BaseModel):
    village_id: int
    assignee_id: int
    task_type: TaskType
    description: Optional[str] = Field(default=None, max_length=300)
    priority: Literal["LOW", "MEDIUM", "HIGH"] = "MEDIUM"


class TaskUpdate(BaseModel):
    status: Literal["assigned", "in_progress", "completed"]
    note: Optional[str] = Field(default=None, max_length=300)


# ---------- chatbot ----------
class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    language: str = "Auto"
    history: List[ChatTurn] = []


class ChatResponse(BaseModel):
    reply: str
