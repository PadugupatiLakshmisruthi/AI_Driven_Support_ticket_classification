"""Text cleaning, category prediction and priority rules.

clean_text() is identical to the notebook, so the saved model receives the
same kind of input it was trained on.
"""
import os
import re

import joblib
import numpy as np
import nltk
from nltk.corpus import stopwords
from nltk.stem import WordNetLemmatizer

MODEL_PATH = os.path.join(os.path.dirname(__file__), "model", "ticket_model.joblib")


def _ensure_nltk_data():
    try:
        stopwords.words("english")
        WordNetLemmatizer().lemmatize("tests")
    except LookupError:
        nltk.download("stopwords", quiet=True)
        nltk.download("wordnet", quiet=True)


_ensure_nltk_data()
STOP_WORDS = set(stopwords.words("english")) - {"not", "no"}
LEMMATIZER = WordNetLemmatizer()


def clean_text(text):
    text = str(text).lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    words = [LEMMATIZER.lemmatize(w) for w in text.split()
             if w not in STOP_WORDS and len(w) > 2]
    return " ".join(words)


# ---------------------------------------------------------------- model
if not os.path.exists(MODEL_PATH):
    raise SystemExit(
        "Model file not found.\nCopy ticket_model.joblib into the 'model' folder: "
        + MODEL_PATH
    )

MODEL = joblib.load(MODEL_PATH)
CATEGORIES = list(MODEL.classes_)


def predict_category(text):
    """Return (category, margin, top3).

    LinearSVC has no probabilities, so confidence is the margin between the
    best and the second-best category score. A small margin means the ticket
    is ambiguous and should be reviewed by a person.
    """
    cleaned = clean_text(text)
    scores = MODEL.decision_function([cleaned])[0]
    order = np.argsort(scores)[::-1]
    top, second = order[0], order[1]
    margin = float(scores[top] - scores[second])
    top3 = [(CATEGORIES[i], round(float(scores[i]), 3)) for i in order[:3]]
    return CATEGORIES[top], margin, top3


# ------------------------------------------------------------- priority
HIGH_WORDS = ["urgent", "asap", "immediately", "critical", "outage", "down",
              "cannot", "cant", "unable", "not working", "failed", "crash",
              "locked", "blocked", "security", "virus", "deadline", "emergency"]
MEDIUM_WORDS = ["issue", "problem", "error", "slow", "delay", "expire",
                "reset", "request", "need", "help"]
BLOCKING_CATEGORIES = {"Access", "Administrative rights"}


def _found(words, text):
    return [w for w in words if re.search(r"\b" + re.escape(w) + r"\b", text)]


def rule_priority(text, category=None):
    """Return (priority, reason). Rules are readable by a support manager."""
    t = str(text).lower()
    high = _found(HIGH_WORDS, t)
    medium = _found(MEDIUM_WORDS, t)
    if high:
        return "High", "Urgent or blocking wording: " + ", ".join(high)
    if category in BLOCKING_CATEGORIES and medium:
        return "High", f"{category} problem blocks the user's work ({', '.join(medium)})"
    if medium:
        return "Medium", "Problem or request mentioned: " + ", ".join(medium)
    return "Low", "No urgent or problem wording found"
