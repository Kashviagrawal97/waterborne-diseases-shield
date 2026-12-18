# JalDrishti: Smart Community Health Monitoring & Early Warning System for Water-Borne Diseases

JalDrishti collects **health reports** (villagers, ASHA workers) and **water-quality readings** (test kits or a
sensor), uses **machine learning** to predict outbreak risk (LOW / MEDIUM / HIGH) for every village, and shows the
result on a **risk map** (satellite or street view), a bar chart and a 7-day trend. It raises **alerts** when a
village becomes HIGH risk, lets district officials **allot work** to ASHA workers, and has a **Gemini + LangChain
chatbot** (typing, Hindi keyboard, voice). The whole app works in **English and Hindi**.

> Prototype notes (be upfront about these in a demo):
> the ML model is trained on **synthetic data**, the water sensor is a **simulated script**, and the "seasonal data"
> is a table of average monthly rainfall (replace it with a weather API later).
> SMS reporting, SMS/e-mail notifications and offline mode are not built yet (future scope).

---

## 1. Roles and login (email + password)

| Role | Created by | What they can do |
|---|---|---|
| **Admin** | auto-created on first start | Create, edit, disable, reset the password of and delete ASHA / official / governance accounts. Assign villages to ASHA workers. Add and edit villages (with map position). Sees the dashboard for all villages and the alerts. |
| **ASHA worker** | Admin | Submit health reports and water readings (own villages), verify or reject villager reports, do the work given by the official ("My Work"), see the dashboard of her own villages only. Can change own password. |
| **District official** | Admin | Allot work to ASHA workers and edit it until it is completed, see the dashboard for all villlages and the alerts. Can change own password. |
| **Governance** | Admin | View-only dashboard and alerts. Can change own password. |
| **Villager** | registers himself/herself | Report a problem for the own village and see the status of own reports. |

* A **phone number is required** (exactly 10 digits) when a villager registers and when the admin creates or edits an account.
* Passwords are stored hashed, login returns a signed token that expires, and the backend checks the role on every route.

**Validation flow:** a villager report is `pending` and is **not** counted. The ASHA worker of that village verifies
or rejects it (with a remark). Only verified cases feed the risk score, the alerts and the charts. Reports sent by
ASHA workers themselves count at once.

**Work flow:** the official allots work (water testing, chlorination, ORS, camp ...) to an ASHA worker who covers that
village. She sees it in **My Work**, starts it and marks it completed with a note. It then shows up on the dashboard
under "Recently completed work".

---

## 2. Setup (once)

You need **Python 3.10 or newer** (tested on 3.12). From the project root (the folder that contains `backend`, `frontend`, `ml`):

```bash
python3 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Then create a file named **`.env`** in the project root (next to the `backend` folder) and paste this into it:

```
# Chatbot (free key: https://aistudio.google.com/app/apikey)
GOOGLE_API_KEY=your-key-here

# Login
JWT_SECRET=put-a-long-random-text-here
ADMIN_EMAIL=admin@jaldrishti.in
ADMIN_PASSWORD=Admin@123

# Secret password of the water sensor
DEVICE_KEY=dev-sensor-key
```

Change the values to your own:

| Setting | What it is |
|---|---|
| `GOOGLE_API_KEY` | Free Gemini key from https://aistudio.google.com/app/apikey. Needed **only for the chatbot**. |
| `JWT_SECRET` | A long random text that signs the login tokens. Change it and keep it private. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | The first admin account (created only if no admin exists yet). |
| `DEVICE_KEY` | Secret password of the sensor. The sensor script and the backend both read it from this file. |

`.env` is hidden on a Mac (press `Cmd + Shift + .` in Finder to see it). It must sit next to the `backend` folder.
Never upload `.env` to GitHub.

---

## 3. Run the project (three terminals)

The backend and the frontend run separately. **Always start the commands from the paths shown below.**

**Terminal 1 - backend** (project root, venv active):
```bash
source venv/bin/activate
uvicorn backend.main:app
```
It runs on **http://localhost:8000** (API docs: http://localhost:8000/docs).
While editing code you can add `--reload --reload-dir backend --reload-dir ml --reload-dir genai`.
If you change `.env`, stop the backend with `Ctrl + C` and start it again.

**Terminal 2 - frontend** (the `frontend` folder):
```bash
cd frontend
python3 -m http.server 5500
```
Now open **http://localhost:5500** in the browser. (Serving it from `localhost` is needed for the microphone.)
The page needs internet for the fonts, the Chart.js charts and the map (Leaflet and the map tiles).

**Terminal 3 - water sensor (optional, see section 5)** (project root, venv active):
```bash
python iot/fake_sensor.py
```

The frontend talks to the backend at `http://localhost:8000` (the `API_BASE` line at the top of `frontend/script.js`).
The SQLite database `health_surveillance.db` is created in the folder from which you start `uvicorn`, so **always
start the backend from the project root**.

### First use
1. Log in as **admin** (`admin@jaldrishti.in` / `Admin@123`, or whatever you put in `.env`).
2. **Manage Villages**: add each village with its district, population and **latitude and longitude**
   (tip: in Google Maps right-click the village and click the two numbers to copy them). Villages without a
   position are not shown on the map. You can fix them later with **Edit**.
3. **User Accounts**: create the ASHA, official and governance accounts, and assign villages to each ASHA worker.
4. Villagers register themselves from the login page. ASHA workers then verify their reports.

---

## 4. The dashboard

* Summary cards: villages, verified cases (3 days), high-risk villages, pending reports, work in progress, work completed.
* **Village risk map**: every village is a dot coloured by risk (red HIGH, yellow MEDIUM, green LOW). Click a dot to see
  the risk level and score, the cases of the last 3 days and the **latest water quality** (turbidity, pH, TDS; unsafe
  values are marked with a warning sign). "Open details" opens the village below.
  Drag to move the map, use the **+ / -** buttons to zoom, use the layer button (top right) to switch between
  satellite and street map.
* Bar chart of verified cases per village (most dangerous on top, coloured by risk) and the 7-day case trend.
* Recently completed work, and the details of the selected village (reports, work, latest turbidity).
* Language button (English / हिन्दी), and the chatbot at the bottom right.

---

## 5. Water sensor (simulated)

There is no real hardware, so `iot/fake_sensor.py` plays the part of a low-cost sensor (for example ESP32 with
turbidity, pH and TDS probes). It sends a reading for the **first three villages** in the database every 6 seconds,
and the first one is made to look contaminated so that a HIGH alert can be shown.

1. Start the backend (Terminal 1) and add villages (see "First use").
2. In a new terminal (project root, venv active) run: `python iot/fake_sensor.py`
3. You should see lines like `Village 2 -> {...} | status: 200`. Stop it with `Ctrl + C`.
4. Refresh the dashboard and click a village dot: the **Water quality** box shows the new reading.

How it works: the sensor sends `POST /water-reading` with a JSON body `{village_id, turbidity, ph, tds}` and the header
`X-Device-Key: <DEVICE_KEY>`. The backend accepts it only if the key matches `DEVICE_KEY` in `.env`. A real sensor
only has to send the same request, so the backend does not need to change. ASHA workers can also type the same
three values in **Submit Water Reading** when no sensor is installed.

Notes: the readings are saved in the database like any other reading and can change the risk of the villages. Run
the script only when you want to show the sensor. If you see `status: 401`, the key in `.env` is different or the
backend was not restarted after changing it.

---

## 6. Folder structure
```
backend/    main.py (routes), auth.py (login, roles), database.py, schemas.py
frontend/   index.html (landing, login, app), style.css, script.js, i18n.js, chat.js, landing.js, images/
ml/         train_model.py, predict.py, outbreak_model.pkl
iot/        fake_sensor.py
genai/      chatbot.py   (add .txt/.md documents in genai/knowledge/)
requirements.txt, .env (yours, not shared)
```

## 7. How the ML works
`ml/train_model.py` makes synthetic data (cases in the last 3 days, case growth rate, turbidity, pH, rainfall) and
trains a Random Forest (150 trees, depth 6). `ml/predict.py` turns the probability into **LOW (< 0.35), MEDIUM
(< 0.65) or HIGH**. Cases come from **verified** reports only. Rainfall comes from the average of the current month
(`SEASONAL_RAINFALL` in `main.py`). A village with no water reading yet uses neutral values (2 NTU, pH 7).
A HIGH village creates an alert, at most once every 6 hours per village.
Because the training labels are made up, the model's accuracy says nothing about real outbreaks. Retrain it on
confirmed outbreak records before any real use.

## 8. Chatbot
Reply-language dropdown, Hindi on-screen keyboard (button with अ), voice input (Chrome / Edge). It answers from a
built-in health knowledge base with Gemini (retrieval-augmented generation) and gives general information only.
Add your own verified documents in `genai/knowledge/`.

## 9. Updating an existing copy
When you copy new files over an old project, **keep your `health_surveillance.db` and your `.env`**.
New database columns are added automatically at start, and your data stays. Restart the backend, then reload the
page (Safari: `Cmd + R`; if old files still show, use Develop > Empty Caches).

## 10. Troubleshooting
| Problem | Fix |
|---|---|
| Red dot "Backend not running" | Start Terminal 1 (`uvicorn backend.main:app`) from the project root |
| Page does not open on 5500 | Start Terminal 2 from inside the `frontend` folder, then open http://localhost:5500 |
| "Wrong email or password" | Use an account created by the admin, or the admin from `.env`. The `.env` admin is created only if the database has no admin yet |
| Map is grey or empty | No internet, or the villages have no latitude and longitude (Admin -> Manage Villages -> Edit) |
| Water quality shows "No water reading yet" | No reading for that village yet. Submit one as ASHA or run the sensor script |
| Chat says "not set up yet" | Put `GOOGLE_API_KEY` in `.env` (next to `backend`, file named exactly `.env`), restart the backend |
| Sensor script shows `status: 401` | `DEVICE_KEY` differs or the backend was not restarted after editing `.env` |
| Phone number is refused | It must be exactly 10 digits |
| Villager report does not change the risk | Correct: the ASHA worker must verify it first |
| Cannot allot work to an ASHA | The ASHA must have that village assigned (Admin -> User Accounts -> Villages / Edit) |
| New features not visible after copying files | Restart the backend and reload the page without cache |
| Forgot the admin password | Run from the project root: `python -c "from backend.database import SessionLocal, User; from backend.auth import hash_password; db=SessionLocal(); u=db.query(User).filter(User.role=='admin').first(); print(u.email); u.password_hash=hash_password('Admin@123'); db.commit()"` |
