# Ticket Desk: Support Ticket Classification & Prioritization Web App

Web application built on the FUTURE_ML_02 model. Customers submit support tickets,
the trained model suggests a category, a rule engine assigns High / Medium / Low
priority, and staff manage tickets from a dashboard.

## Features
- Login and registration with hashed passwords, customer and staff roles
- Ticket form with live category and priority suggestion while typing
- Category prediction with the tuned Linear SVM (TF-IDF) from the notebook
- Explainable priority: every ticket shows the words that triggered its level
- Low-confidence flag: tickets where the top two categories are close are marked "Needs review"
- Dashboard with search, filters (category, priority, status), pagination
- Staff can change status, correct category and priority, and add notes
- Analytics: volume by category, priority and status, last 14 days, share of tickets corrected by staff

## Run it
1. Copy `ticket_model.joblib` from your FUTURE_ML_02 repo into the `model/` folder.
2. Open a terminal in this folder and run:
   ```
   pip install -r requirements.txt
   python app.py
   ```
3. Open http://127.0.0.1:5000

The first run downloads the NLTK stopwords and wordnet data (needs internet once).
Use the same Python environment you trained the model in, so scikit-learn versions match.

## Accounts
- Customer: register with the staff code field empty.
- Staff: register with the staff code (default `STAFF2026`). Change it before a demo:
  `set STAFF_CODE=mycode` (Windows) or `export STAFF_CODE=mycode` (Mac/Linux).

## Project structure
```
app.py            Flask routes, database, login, dashboard logic
nlp.py            text cleaning, model loading, category prediction, priority rules
templates/        HTML pages (Bootstrap 5)
static/style.css  styling
model/            put ticket_model.joblib here
tickets.db        SQLite database, created automatically
```

## Priority rules
- High: urgent or blocking words (urgent, cannot, failed, outage, locked ...), or any problem
  in the Access / Administrative rights categories
- Medium: a problem or request is mentioned
- Low: otherwise
Words are matched as whole words, so "download" does not trigger "down".

## Limitations
- Model accuracy is about 86% on the training dataset; very short tickets are harder to classify.
- Priority is rule-based because the dataset has no priority labels; its accuracy is not measured.
- The "corrected by staff" rate in Analytics gives a live view of how often the model is wrong.
- Data is stored in a local SQLite file; use PostgreSQL/MySQL and HTTPS for real deployment.
