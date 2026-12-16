"""
Loads the trained model and turns raw numbers into a risk level + message.
ensure_model() trains the model automatically if it has not been trained yet.
A simple rule-based score is kept as a last-resort fallback so the API never breaks.
"""

import os
import joblib

MODEL_PATH = os.path.join(os.path.dirname(__file__), "outbreak_model.pkl")
_cached = None


def ensure_model(force=False):
    """Train the model if ml/outbreak_model.pkl does not exist yet (takes a few seconds).
    Called automatically when the backend starts, so you never have to train by hand."""
    global _cached
    if os.path.exists(MODEL_PATH) and not force:
        return
    print("Training the outbreak-risk model (only needed once)...")
    try:
        from ml.train_model import train_and_save      # normal case: run from the project root
    except ImportError:
        from train_model import train_and_save         # when this file is run directly
    train_and_save(MODEL_PATH)
    _cached = None


def _load_model():
    global _cached
    if _cached is None and os.path.exists(MODEL_PATH):
        try:
            _cached = joblib.load(MODEL_PATH)
        except Exception as e:      # e.g. saved with a different scikit-learn version
            print(f"Saved model could not be loaded ({e}); training a new one...")
            ensure_model(force=True)
            _cached = joblib.load(MODEL_PATH)
    return _cached


def rule_based_score(cases_3days, case_growth_rate, turbidity, ph, rainfall_mm):
    """Fallback used only if the ML model hasn't been trained yet."""
    score = (
        0.35 * min(cases_3days / 40, 1) +
        0.25 * min(case_growth_rate / 5, 1) +
        0.20 * min(turbidity / 15, 1) +
        0.10 * (1 if (ph < 6.5 or ph > 8.5) else 0) +
        0.10 * min(rainfall_mm / 250, 1)
    )
    return round(score, 2)


def predict_risk(cases_3days, case_growth_rate, turbidity, ph, rainfall_mm):
    bundle = _load_model()

    if bundle is not None:
        model = bundle["model"]
        features = [[cases_3days, case_growth_rate, turbidity, ph, rainfall_mm]]
        score = float(model.predict_proba(features)[0][1])
    else:
        score = rule_based_score(cases_3days, case_growth_rate, turbidity, ph, rainfall_mm)

    if score >= 0.65:
        level = "HIGH"
        message = ("HIGH RISK: Rising cases + poor water quality detected. "
                    "Recommend immediate water testing, chlorination, and ORS distribution.")
    elif score >= 0.35:
        level = "MEDIUM"
        message = ("MEDIUM RISK: Some warning signs present. "
                    "Recommend closer monitoring and awareness campaign in this village.")
    else:
        level = "LOW"
        message = "LOW RISK: No significant warning signs currently."

    return {"risk_score": round(score, 2), "risk_level": level, "message": message}


if __name__ == "__main__":
    # quick manual test
    print(predict_risk(cases_3days=18, case_growth_rate=3.2, turbidity=9.5, ph=6.2, rainfall_mm=140))
