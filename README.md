# JalDrishti: Smart Community Health Monitoring & Early Warning System for Water-Borne Diseases

Collects **health reports** (villagers, ASHA workers) and **water-quality readings** (test kits, sensors),
uses **machine learning** to predict outbreak risk (LOW / MEDIUM / HIGH) for every village, shows the most
dangerous villages first (bar graph, trend, ranking table), raises **alerts** when risk is HIGH, lets district
officials **allot work** to ASHA workers, and includes a **Gemini + LangChain RAG chatbot** (typing, Hindi
keyboard, voice). Dashboard in **English and Hindi**.

> Prototype notes (be upfront about these in a demo): the ML model is trained on **synthetic data**, the water
> sensor is a **simulated script**, and "seasonal data" is an average monthly rainfall table (swap for a weather API).
> SMS reporting and SMS/e-mail notifications are not built yet (future scope).

## Roles and login (email + password)
| Role | Created by | Can do |
|---|---|---|
| **Admin** | auto-created on first start | Create, disable, reset password and **delete** ASHA / official / governance accounts; assign villages to ASHA workers; add villages |
| **ASHA worker** | Admin | Submit health reports and water readings (own villages), verify villager reports, do allotted work ("My Work"), see the dashboard. No district alerts. |
| **District official** | Admin | Allot work to ASHA workers, see dashboard and alerts |
| **Governance** | Admin | View-only dashboard and alerts |
| **Villager** | registers himself | Report a problem (own village), see status of own reports. No district dashboard or alerts. |

Passwords are stored hashed; login returns a signed token; the backend checks the role on every route.

**Validation flow:** a villager report is `pending` and is NOT counted. The ASHA worker of that village verifies
or rejects it (and may correct the number of cases). Only verified cases feed the risk score, alerts and charts.

**Work flow:** a district official allots work (water testing, chlorination, ORS, camp ...) to an ASHA worker
for one of her villages. She sees it in **My Work**, clicks Start / Mark completed (with a note), and it appears
on everyone's dashboard under "Recently completed work".

## Setup (once)
Python 3.12, from the project root:
```bash
python3.12 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                # then edit .env (Gemini key, JWT_SECRET, admin password)
```
**If you used the older version (no login): stop the server and delete `health_surveillance.db` first.**

## Run
```bash
uvicorn backend.main:app            # add: --reload --reload-dir backend --reload-dir ml --reload-dir genai   while editing code
```
On first start the admin is created: **admin@jaldrishti.in / Admin@123** (from `.env`).
API docs: http://localhost:8000/docs

Open `frontend/index.html` with VS Code **Go Live** (the microphone needs localhost). The page needs internet for
fonts and Chart.js (loaded from CDNs).

On first start only the admin account exists: log in as admin, then add villages and create the ASHA, official and governance accounts (Admin -> Manage Villages / User Accounts).

Fake sensor (add villages 1-3 first; Ctrl+C to stop): `python iot/fake_sensor.py` (sends `X-Device-Key`).

## Folder structure
```
backend/    main.py (routes), auth.py (login, roles), database.py, schemas.py
frontend/   index.html (landing + login + app), style.css, script.js, i18n.js, chat.js, images/hero.jpg
ml/         train_model.py, predict.py
iot/        fake_sensor.py
genai/      chatbot.py   (add .txt/.md documents in genai/knowledge/)
requirements.txt, .env.example
```

## How the ML works
`ml/train_model.py` makes synthetic data (cases in last 3 days, case growth rate, turbidity, pH, rainfall) and trains
a Random Forest. `ml/predict.py` turns the probability into LOW (< 0.35), MEDIUM (< 0.65) or HIGH. Cases come from
**verified** reports only; rainfall comes from the current month's seasonal average (`SEASONAL_RAINFALL` in `main.py`).
Note: in dry months (Dec-Feb) the same cases give a lower score than in the monsoon. That is the seasonal effect.

## Chatbot
Reply language dropdown, Hindi on-screen keyboard (अ button), voice input (Chrome/Edge). RAG over a built-in
health knowledge base with Gemini; free-tier safety net with caching and retry. Add verified documents in `genai/knowledge/`.

## Troubleshooting
| Problem | Fix |
|---|---|
| "Old database detected" | Delete `health_surveillance.db` and restart |
| "Wrong email or password" | Use an account created by the admin, or the admin from `.env` |
| Charts missing | No internet (Chart.js is loaded online) |
| Villager report does not change risk | Correct: the ASHA worker must verify it first |
| Cannot allot work to an ASHA | The ASHA must have that village assigned (Admin -> User Accounts -> Villages) |
| Chat says "not set up yet" | Add `GOOGLE_API_KEY` to `.env`, restart |
| Red dot "Backend not running" | Start uvicorn (command above) |