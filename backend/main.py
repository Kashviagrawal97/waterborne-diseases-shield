"""
Main FastAPI backend for the Smart Health Surveillance & Early Warning System.

Run with (from the project root):
    uvicorn backend.main:app

ROLES
    admin       creates ASHA / official / governance accounts, manages villages
    asha        submits health reports + water readings, verifies villager reports, does allotted work
    official    district health official: allots work to ASHA workers
    governance  read-only (dashboard + alerts)
    villager    self-registers, reports problems, sees the status of own reports (no district data)
"""

import sys, os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import datetime
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from backend.database import (
    init_db, get_db, SessionLocal, User, AshaVillage, Village, HealthReport, WaterReading, Alert, Task,
)
from backend.schemas import (
    LoginIn, RegisterIn, UserCreateIn, UserUpdateIn, PasswordChangeIn, VillageIn, HealthReportIn, VillagerReportIn,
    ReviewIn, WaterReadingIn, RiskResponse, TaskIn, TaskUpdate, ChatRequest, ChatResponse,
)
from backend.auth import (
    hash_password, verify_password, create_token, get_current_user, get_optional_user, require_roles,
)
from ml.predict import predict_risk, ensure_model
from genai.chatbot import hygiene_chatbot, ChatbotError

staff_user = require_roles("admin", "asha", "official", "governance")      # everyone except villagers
alert_viewer = require_roles("admin", "official", "governance")            # alerts: not for ASHA workers or villagers

ALERT_COOLDOWN_HOURS = 6
DEVICE_KEY = os.environ.get("DEVICE_KEY", "dev-sensor-key")      # used by the IoT sensor script
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@jaldrishti.in")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "Admin@123")

# Average monthly rainfall (mm) for the North-East, capped at 250 (the range the model was trained on).
# Used as the "seasonal data" input; swap for a live weather API in production.
SEASONAL_RAINFALL = {1: 15, 2: 30, 3: 75, 4: 140, 5: 230, 6: 250,
                     7: 250, 8: 250, 9: 220, 10: 130, 11: 30, 12: 12}

app = FastAPI(title="Smart Water-Borne Disease Early Warning System")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

init_db()
ensure_model()


def _now():
    return datetime.datetime.utcnow()


def _bootstrap_admin():
    """Create the first admin account if there is none (so someone can log in and create the others)."""
    db = SessionLocal()
    try:
        if db.query(User).filter(User.role == "admin").first() is None:
            db.add(User(name="System Admin", email=ADMIN_EMAIL.lower(), role="admin",
                        password_hash=hash_password(ADMIN_PASSWORD)))
            db.commit()
            print(f"First admin created: {ADMIN_EMAIL} / {ADMIN_PASSWORD}  (change it in .env: ADMIN_EMAIL, ADMIN_PASSWORD)")
    finally:
        db.close()


_bootstrap_admin()


# ---------- helpers ----------
def _village_or_404(db: Session, village_id: int) -> Village:
    v = db.get(Village, village_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Village not found")
    return v


def _asha_village_ids(db: Session, user_id: int):
    return [r.village_id for r in db.query(AshaVillage).filter(AshaVillage.user_id == user_id).all()]


def _check_asha_covers(db: Session, user: User, village_id: int):
    if village_id not in _asha_village_ids(db, user.id):
        raise HTTPException(status_code=403, detail="This village is not assigned to you")


def user_out(db: Session, u: User) -> dict:
    out = {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "phone": u.phone,
           "district": u.district, "is_active": u.is_active, "village_id": u.village_id}
    if u.role == "asha":
        ids = _asha_village_ids(db, u.id)
        names = [v.name for v in db.query(Village).filter(Village.id.in_(ids)).all()] if ids else []
        out["village_ids"], out["village_names"] = ids, names
    if u.role == "villager" and u.village_id:
        v = db.get(Village, u.village_id)
        out["village_name"] = v.name if v else None
    return out


def _login_response(db: Session, u: User) -> dict:
    return {"token": create_token(u), "user": user_out(db, u)}


# ---------- AUTH ----------
@app.post("/auth/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    """Self-registration for villagers only. Other roles are created by the admin."""
    _village_or_404(db, body.village_id)
    user = User(name=body.name.strip(), email=body.email.lower(), role="villager", phone=body.phone,
                village_id=body.village_id, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This email is already registered")
    db.refresh(user)
    return _login_response(db, user)


@app.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account is disabled. Contact the admin")
    return _login_response(db, user)


@app.post("/auth/change-password")
def change_password(body: PasswordChangeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Any logged-in user changes their own password (must know the current one)."""
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is wrong")
    if body.old_password == body.new_password:
        raise HTTPException(status_code=400, detail="New password must be different from the current one")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"changed": True}


@app.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_out(db, user)


# ---------- ADMIN: accounts ----------
def _set_asha_villages(db: Session, user_id: int, village_ids):
    db.query(AshaVillage).filter(AshaVillage.user_id == user_id).delete()
    for vid in set(village_ids):
        if db.get(Village, vid) is None:
            raise HTTPException(status_code=404, detail=f"Village {vid} not found")
        db.add(AshaVillage(user_id=user_id, village_id=vid))


@app.post("/admin/users")
def create_user(body: UserCreateIn, admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    user = User(name=body.name.strip(), email=body.email.lower(), role=body.role, phone=body.phone,
                district=body.district, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This email is already registered")
    if body.role == "asha":
        _set_asha_villages(db, user.id, body.village_ids)
    db.commit()
    return user_out(db, user)


@app.get("/admin/users")
def list_users(role: Optional[str] = None, admin: User = Depends(require_roles("admin")),
               db: Session = Depends(get_db)):
    q = db.query(User).order_by(User.role, User.name)
    if role:
        q = q.filter(User.role == role)
    return [user_out(db, u) for u in q.all()]


@app.patch("/admin/users/{user_id}")
def update_user(user_id: int, body: UserUpdateIn, admin: User = Depends(require_roles("admin")),
                db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if body.name is not None:
        user.name = body.name.strip()
    if body.email is not None:
        user.email = body.email.lower()
    if body.phone is not None:
        user.phone = body.phone
    if body.district is not None:
        user.district = body.district.strip() or None
    if body.village_id is not None:
        if user.role != "villager":
            raise HTTPException(status_code=400, detail="Only villagers belong to a single village")
        _village_or_404(db, body.village_id)
        user.village_id = body.village_id
    if body.is_active is not None:
        if user.id == admin.id and not body.is_active:
            raise HTTPException(status_code=400, detail="You cannot disable your own account")
        user.is_active = body.is_active
    if body.password:
        user.password_hash = hash_password(body.password)
    if body.village_ids is not None:
        if user.role != "asha":
            raise HTTPException(status_code=400, detail="Only ASHA workers have assigned villages")
        _set_asha_villages(db, user.id, body.village_ids)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This email is already registered")
    return user_out(db, user)


@app.delete("/admin/users/{user_id}")
def delete_user(user_id: int, admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """Permanently delete an account. Past reports and finished work stay (they keep the person's name as text)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if user.role == "asha":
        db.query(AshaVillage).filter(AshaVillage.user_id == user.id).delete()
        db.query(Task).filter(Task.assignee_id == user.id, Task.status != "completed").delete()   # unfinished work goes too
    db.delete(user)
    db.commit()
    return {"deleted": user_id}


@app.get("/staff")
def list_asha_staff(user: User = Depends(require_roles("official", "admin")), db: Session = Depends(get_db)):
    """ASHA workers who can receive work, with their villages and workload."""
    out = []
    for u in db.query(User).filter(User.role == "asha", User.is_active == True).order_by(User.name).all():  # noqa: E712
        d = user_out(db, u)
        d["tasks_open"] = db.query(func.count(Task.id)).filter(Task.assignee_id == u.id, Task.status != "completed").scalar() or 0
        d["tasks_completed"] = db.query(func.count(Task.id)).filter(Task.assignee_id == u.id, Task.status == "completed").scalar() or 0
        out.append(d)
    return out


# ---------- VILLAGES ----------
@app.get("/villages")
def list_villages(db: Session = Depends(get_db)):
    """Public: the register page needs the village list."""
    return db.query(Village).order_by(Village.name).all()


def _check_coords(v: VillageIn):
    if (v.latitude is None) != (v.longitude is None):
        raise HTTPException(status_code=400, detail="Enter both latitude and longitude, or leave both empty")


@app.post("/villages")
def add_village(v: VillageIn, admin: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    _check_coords(v)
    village = Village(name=v.name.strip(), district=v.district.strip(), population=v.population,
                      latitude=v.latitude, longitude=v.longitude)
    db.add(village)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A village with this name already exists")
    db.refresh(village)
    return village


@app.put("/villages/{village_id}")
def edit_village(village_id: int, v: VillageIn, admin: User = Depends(require_roles("admin")),
                 db: Session = Depends(get_db)):
    _check_coords(v)
    village = _village_or_404(db, village_id)
    village.name, village.district, village.population = v.name.strip(), v.district.strip(), v.population
    village.latitude, village.longitude = v.latitude, v.longitude
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A village with this name already exists")
    db.refresh(village)
    return village


# ---------- HEALTH REPORTS ----------
@app.post("/health-report")
def submit_health_report(report: HealthReportIn, user: User = Depends(require_roles("asha")),
                         db: Session = Depends(get_db)):
    """ASHA worker report: trusted, counted immediately."""
    _village_or_404(db, report.village_id)
    _check_asha_covers(db, user, report.village_id)
    entry = HealthReport(village_id=report.village_id, reported_by=f"ASHA - {user.name}",
                         reporter_user_id=user.id, symptom=report.symptom, num_cases=report.num_cases,
                         source="asha", status="verified", verified_by=user.name, verified_at=_now())
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@app.post("/villager-report")
def submit_villager_report(report: VillagerReportIn, user: User = Depends(require_roles("villager")),
                           db: Session = Depends(get_db)):
    """Villager report for their own village: saved as 'pending', not counted until an ASHA worker verifies it."""
    if not user.village_id:
        raise HTTPException(status_code=400, detail="Your account has no village")
    entry = HealthReport(village_id=user.village_id, reported_by=f"Villager - {user.name}",
                         reporter_user_id=user.id, symptom=report.symptom, num_cases=report.num_cases,
                         source="villager", status="pending", reporter_phone=user.phone,
                         description=report.description)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@app.get("/my-reports")
def my_reports(user: User = Depends(require_roles("villager")), db: Session = Depends(get_db)):
    rows = db.query(HealthReport).filter(HealthReport.reporter_user_id == user.id) \
             .order_by(HealthReport.date.desc()).all()
    return [{"id": r.id, "date": r.date, "symptom": r.symptom, "num_cases": r.num_cases,
             "status": r.status, "remarks": r.remarks, "verified_by": r.verified_by} for r in rows]


@app.get("/pending-reports")
def pending_reports(user: User = Depends(require_roles("asha")), db: Session = Depends(get_db)):
    """Villager reports waiting for validation, only from this ASHA worker's villages."""
    ids = _asha_village_ids(db, user.id)
    if not ids:
        return []
    rows = (db.query(HealthReport, Village.name, Village.district)
            .join(Village, HealthReport.village_id == Village.id)
            .filter(HealthReport.status == "pending", HealthReport.village_id.in_(ids))
            .order_by(HealthReport.date.asc()).all())
    return [{"id": r.id, "village_id": r.village_id, "village_name": vn, "district": vd,
             "reported_by": r.reported_by, "reporter_phone": r.reporter_phone, "symptom": r.symptom,
             "num_cases": r.num_cases, "description": r.description, "date": r.date} for r, vn, vd in rows]


@app.patch("/health-report/{report_id}/review")
def review_report(report_id: int, body: ReviewIn, user: User = Depends(require_roles("asha")),
                  db: Session = Depends(get_db)):
    report = db.get(HealthReport, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    _check_asha_covers(db, user, report.village_id)
    if report.status != "pending":
        raise HTTPException(status_code=409, detail=f"This report was already {report.status}")
    if body.action == "verify":
        report.status = "verified"
        if body.num_cases:
            report.num_cases = body.num_cases
    else:
        report.status = "rejected"
    report.verified_by = user.name
    report.verified_at = _now()
    report.remarks = body.remarks
    db.commit()
    return {"id": report.id, "status": report.status}


@app.get("/health-report/{village_id}")
def get_health_reports(village_id: int, user: User = Depends(staff_user), db: Session = Depends(get_db)):
    if user.role == "asha":
        _check_asha_covers(db, user, village_id)
    rows = db.query(HealthReport).filter(HealthReport.village_id == village_id) \
             .order_by(HealthReport.date.asc()).all()
    return [{"id": r.id, "date": r.date, "reported_by": r.reported_by, "symptom": r.symptom,
             "num_cases": r.num_cases, "status": r.status, "source": r.source} for r in rows]


# ---------- WATER READINGS ----------
@app.post("/water-reading")
def submit_water_reading(reading: WaterReadingIn, x_device_key: Optional[str] = Header(default=None),
                         user: Optional[User] = Depends(get_optional_user), db: Session = Depends(get_db)):
    """From an ASHA worker (test kit) or from the IoT sensor (X-Device-Key header)."""
    _village_or_404(db, reading.village_id)
    if x_device_key is not None:
        if x_device_key != DEVICE_KEY:
            raise HTTPException(status_code=401, detail="Invalid device key")
    elif user is not None and user.role == "asha":
        _check_asha_covers(db, user, reading.village_id)
    else:
        raise HTTPException(status_code=403, detail="Only ASHA workers or registered sensors can submit readings")
    entry = WaterReading(**reading.model_dump())
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@app.get("/water-reading/{village_id}")
def get_water_readings(village_id: int, user: User = Depends(staff_user), db: Session = Depends(get_db)):
    if user.role == "asha":
        _check_asha_covers(db, user, village_id)
    return db.query(WaterReading).filter(WaterReading.village_id == village_id) \
             .order_by(WaterReading.date.asc()).all()


# ---------- RISK PREDICTION ----------
def _verified_cases_since(db: Session, village_id: int, cutoff) -> int:
    return db.query(func.sum(HealthReport.num_cases)).filter(
        HealthReport.village_id == village_id, HealthReport.status == "verified",
        HealthReport.date >= cutoff).scalar() or 0


def compute_risk(db: Session, village_id: int) -> dict:
    now = _now()
    cases_3days = _verified_cases_since(db, village_id, now - datetime.timedelta(days=3))
    cases_7days = _verified_cases_since(db, village_id, now - datetime.timedelta(days=7))
    prev_4days = max(cases_7days - cases_3days, 0)
    growth = (cases_3days / prev_4days) if prev_4days > 0 else float(cases_3days > 0) * 2

    latest = db.query(WaterReading).filter(WaterReading.village_id == village_id) \
               .order_by(WaterReading.date.desc()).first()
    turbidity = latest.turbidity if latest else 2.0
    ph = latest.ph if latest else 7.0
    rainfall_mm = float(SEASONAL_RAINFALL[now.month])          # seasonal input

    result = predict_risk(cases_3days, growth, turbidity, ph, rainfall_mm)
    return {"result": result, "cases_3days": int(cases_3days), "cases_7days": int(cases_7days),
            "turbidity": latest.turbidity if latest else None, "rainfall_mm": rainfall_mm}


def maybe_create_alert(db: Session, village_id: int, result: dict):
    """One HIGH alert per village per cooldown window (the dashboard refreshes often)."""
    if result["risk_level"] != "HIGH":
        return
    since = _now() - datetime.timedelta(hours=ALERT_COOLDOWN_HOURS)
    if db.query(Alert).filter(Alert.village_id == village_id, Alert.risk_level == "HIGH",
                              Alert.date >= since).first() is None:
        db.add(Alert(village_id=village_id, risk_level="HIGH", risk_score=result["risk_score"],
                     message=result["message"]))
        db.commit()


@app.get("/predict-risk/{village_id}", response_model=RiskResponse)
def get_risk(village_id: int, user: User = Depends(staff_user), db: Session = Depends(get_db)):
    _village_or_404(db, village_id)
    if user.role == "asha":
        _check_asha_covers(db, user, village_id)
    data = compute_risk(db, village_id)
    maybe_create_alert(db, village_id, data["result"])
    return RiskResponse(village_id=village_id, **data["result"])


# ---------- DASHBOARD STATISTICS ----------
@app.get("/stats/villages")
def village_stats(user: User = Depends(staff_user), db: Session = Depends(get_db)):
    rows = []
    vq = db.query(Village)
    if user.role == "asha":                      # an ASHA worker sees only her own villages
        vq = vq.filter(Village.id.in_(_asha_village_ids(db, user.id) or [-1]))
    for v in vq.all():
        data = compute_risk(db, v.id)
        res = data["result"]
        maybe_create_alert(db, v.id, res)
        pending = db.query(func.count(HealthReport.id)).filter(
            HealthReport.village_id == v.id, HealthReport.status == "pending").scalar() or 0
        latest_water = db.query(WaterReading).filter(WaterReading.village_id == v.id) \
                         .order_by(WaterReading.date.desc()).first()
        done = db.query(func.count(Task.id)).filter(Task.village_id == v.id, Task.status == "completed").scalar() or 0
        open_ = db.query(func.count(Task.id)).filter(Task.village_id == v.id, Task.status != "completed").scalar() or 0
        rows.append({"village_id": v.id, "name": v.name, "district": v.district, "population": v.population,
                     "latitude": v.latitude, "longitude": v.longitude,
                     "risk_level": res["risk_level"], "risk_score": res["risk_score"],
                     "cases_3days": data["cases_3days"], "cases_7days": data["cases_7days"],
                     "pending_reports": pending, "turbidity": data["turbidity"],
                     "water": ({"turbidity": latest_water.turbidity, "ph": latest_water.ph, "tds": latest_water.tds,
                                "date": latest_water.date.isoformat()} if latest_water else None),
                     "tasks_open": open_, "tasks_completed": done})
    rows.sort(key=lambda r: (r["risk_score"], r["cases_3days"]), reverse=True)
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
    summary = {"villages": len(rows), "cases_3days": sum(r["cases_3days"] for r in rows),
               "high_risk": sum(1 for r in rows if r["risk_level"] == "HIGH"),
               "pending_reports": sum(r["pending_reports"] for r in rows),
               "tasks_open": sum(r["tasks_open"] for r in rows),
               "tasks_completed": sum(r["tasks_completed"] for r in rows),
               "season_rainfall_mm": SEASONAL_RAINFALL[_now().month]}
    return {"summary": summary, "villages": rows}


@app.get("/stats/trend")
def trend(user: User = Depends(staff_user), db: Session = Depends(get_db)):
    """Verified cases per day for the last 7 days (whole district; an ASHA worker sees her own villages)."""
    today = _now().date()
    own = _asha_village_ids(db, user.id) if user.role == "asha" else None
    out = []
    for i in range(6, -1, -1):
        day = today - datetime.timedelta(days=i)
        start = datetime.datetime.combine(day, datetime.time.min)
        tq = db.query(func.sum(HealthReport.num_cases)).filter(
            HealthReport.status == "verified", HealthReport.date >= start,
            HealthReport.date < start + datetime.timedelta(days=1))
        if own is not None:
            tq = tq.filter(HealthReport.village_id.in_(own or [-1]))
        total = tq.scalar() or 0
        out.append({"date": day.isoformat(), "cases": int(total)})
    return out


# ---------- ALERTS ----------
@app.get("/alerts")
def get_alerts(user: User = Depends(alert_viewer), db: Session = Depends(get_db)):
    rows = (db.query(Alert, Village.name).outerjoin(Village, Alert.village_id == Village.id)
            .order_by(Alert.date.desc()).limit(200).all())
    return [{"id": a.id, "village_id": a.village_id, "village_name": vn or f"#{a.village_id}",
             "risk_level": a.risk_level, "risk_score": a.risk_score, "message": a.message, "date": a.date}
            for a, vn in rows]


# ---------- WORK ALLOTMENT ----------
def _task_out(t: Task, village_name: str, assignee_name: str) -> dict:
    return {"id": t.id, "village_id": t.village_id, "village_name": village_name,
            "assignee_id": t.assignee_id, "assignee_name": assignee_name, "task_type": t.task_type,
            "description": t.description, "priority": t.priority, "status": t.status,
            "assigned_by": t.assigned_by, "assigned_at": t.assigned_at,
            "completed_at": t.completed_at, "completion_note": t.completion_note}


@app.post("/tasks")
def allot_task(body: TaskIn, user: User = Depends(require_roles("official")), db: Session = Depends(get_db)):
    village = _village_or_404(db, body.village_id)
    assignee = db.get(User, body.assignee_id)
    if assignee is None or assignee.role != "asha" or not assignee.is_active:
        raise HTTPException(status_code=404, detail="ASHA worker not found")
    if body.village_id not in _asha_village_ids(db, assignee.id):
        raise HTTPException(status_code=400, detail=f"{assignee.name} is not assigned to {village.name}")
    task = Task(**body.model_dump(), assigned_by=user.name, status="assigned")
    db.add(task)
    db.commit()
    db.refresh(task)
    return _task_out(task, village.name, assignee.name)


@app.get("/tasks")
def list_tasks(village_id: Optional[int] = None, mine: bool = False, status: Optional[str] = None,
               limit: int = 100, user: User = Depends(staff_user), db: Session = Depends(get_db)):
    q = (db.query(Task, Village.name, User.name)
         .join(Village, Task.village_id == Village.id).outerjoin(User, Task.assignee_id == User.id))
    if user.role == "asha" and not mine:
        q = q.filter(Task.village_id.in_(_asha_village_ids(db, user.id) or [-1]))
    if village_id is not None:
        q = q.filter(Task.village_id == village_id)
    if mine:
        q = q.filter(Task.assignee_id == user.id)
    if status == "open":
        q = q.filter(Task.status != "completed")
    elif status:
        q = q.filter(Task.status == status)
    q = q.order_by(Task.completed_at.desc() if status == "completed" else Task.assigned_at.desc())
    return [_task_out(t, vn, an or "Removed account") for t, vn, an in q.limit(min(limit, 300)).all()]


@app.patch("/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate, user: User = Depends(require_roles("asha", "official")),
                db: Session = Depends(get_db)):
    """The ASHA worker who was given the work marks it started / completed. Officials can also update."""
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if user.role == "asha" and task.assignee_id != user.id:
        raise HTTPException(status_code=403, detail="This work was not allotted to you")
    task.status = body.status
    if body.status == "completed":
        task.completed_at, task.completion_note = _now(), body.note
    else:
        task.completed_at = None
    db.commit()
    village, assignee = db.get(Village, task.village_id), db.get(User, task.assignee_id)
    return _task_out(task, village.name if village else "?", assignee.name if assignee else "?")


@app.put("/tasks/{task_id}")
def edit_task(task_id: int, body: TaskIn, user: User = Depends(require_roles("official")),
              db: Session = Depends(get_db)):
    """An official changes the details of work that is not finished yet."""
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status == "completed":
        raise HTTPException(status_code=400, detail="Completed work cannot be edited")
    village = _village_or_404(db, body.village_id)
    assignee = db.get(User, body.assignee_id)
    if assignee is None or assignee.role != "asha" or not assignee.is_active:
        raise HTTPException(status_code=404, detail="ASHA worker not found")
    if body.village_id not in _asha_village_ids(db, assignee.id):
        raise HTTPException(status_code=400, detail=f"{assignee.name} is not assigned to {village.name}")
    if body.assignee_id != task.assignee_id:
        task.status = "assigned"          # a new person has not started it yet
    task.village_id, task.assignee_id = body.village_id, body.assignee_id
    task.task_type, task.priority, task.description = body.task_type, body.priority, body.description
    db.commit()
    db.refresh(task)
    return _task_out(task, village.name, assignee.name)


# ---------- CHATBOT ----------
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    try:
        reply = hygiene_chatbot(req.message, req.language, [t.model_dump() for t in req.history])
    except ChatbotError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        print(f"Chat error: {e}")
        raise HTTPException(status_code=502, detail="The assistant could not answer right now. Please try again.")
    return ChatResponse(reply=reply)


@app.get("/")
def root():
    return {"status": "running", "message": "Water-Borne Disease Early Warning System API"}