# SQL Q&A Chatbot (Streamlit + Gemini + MySQL/SQLite)

A simple, end‑to‑end app that lets you **ask questions in plain English** and get answers from your database. It connects directly to **MySQL** _or_ lets you upload a **MySQL `.sql` dump**, which it converts to **SQLite** for local querying. It uses **Google Gemini** to generate SQL and to explain the results in friendly language, all wrapped in a clean **Streamlit** UI.

> Built by 🤖 Vivek Pathak — powered by Gemini & Streamlit.

---

## ✨ Features

- **Two ways to load data**
  - 🔗 **Direct MySQL connection** (host/port/user/password/database)
  - 📁 **Upload `.sql` dump** — auto‑cleaned and imported into a temporary SQLite DB
- **Schema awareness**
  - Detailed table/column listing, row counts, and small sample previews
  - Toggle to show/hide schema
- **AI‑generated SQL**
  - Gemini converts natural‑language questions into **valid MySQL or SQLite** SQL (depending on connection mode)
  - Safety filter blocks dangerous statements (e.g., `DROP DATABASE`, `VACUUM`, `ATTACH/DETACH`, etc.)
- **Clear explanations**
  - Gemini summarizes query results in bullet points for non‑SQL users
- **Conversation memory**
  - Prior Q&A history is shown; recent context is included when generating new SQL
- **Streamlit UX**
  - Progress spinners, success/error toasts, and result tables

---

## 🗂 Project structure

```
.
├── app.py                 # Streamlit app (rename your main file to this)
├── requirements.txt       # Python dependencies
└── README.md              # This file
```

> **Note:** If you’re starting from the provided script, rename it to `app.py` (or update the command accordingly).

---

## 🧱 Architecture (high‑level)

- **UI:** Streamlit components drive input (API key, connection method, question box) and render schema, SQL, and results.
- **DB layer:**
  - **MySQL:** `mysql-connector-python` for live connections
  - **SQLite:** temporary DB created from a sanitized MySQL dump
- **AI layer (Gemini):**
  - **Model:** `gemini-2.0-flash`
  - **Endpoints:** `.../v1beta/models/gemini-2.0-flash:generateContent`
  - Used twice: to **generate SQL** and to **explain results**

---

## ✅ Prerequisites

- Python **3.9+** (3.10/3.11 recommended)
- A **Google Gemini API key** (from [Google AI Studio])
- (Optional) Access to a **MySQL** database

---

## 📦 Installation

```bash
# 1) Clone your repo
git clone <your-repo-url>
cd <your-repo>

# 2) (Recommended) Create and activate a virtualenv
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# 3) Install dependencies
pip install -r requirements.txt
```

**requirements.txt (example):**
```
streamlit
mysql-connector-python
pandas
requests
```

> You don’t need `python-dotenv`; the app reads your Gemini key from the UI input field.

---

## 🚀 Run the app

```bash
# If your main file is named app.py
streamlit run app.py
```

Then open the local URL Streamlit prints in your terminal.

---

## 🔐 Configuration

- **Gemini API Key:** Enter it in the **left panel** of the app (`🔑 API Configuration`).  
- **Model settings:** The app uses a **low temperature (0.1)** and a **max 1000 tokens** for reliable SQL generation and concise explanations.

---

## 🧭 Usage

1. **Choose a connection method:**
   - 🔗 **Connect to MySQL** — enter host, port, username, password, and database; click **Connect**.
   - 📁 **Upload `.sql` file** — the app sanitizes common MySQL‑specific clauses (engine, charset, collations, keys/index definitions, comments, etc.) and imports into a temporary **SQLite** database.
2. **Review the schema** (tables, columns, row counts, and small sample data). Use **Toggle Schema View** as needed.
3. **Ask a question** in plain English (e.g., “Top 5 products by sales”).  
4. The app will:
   - Generate **SQL** targeted to your connected DB type,
   - **Sanitize** the SQL to block risky operations,
   - **Execute** the query,
   - Show a **dataframe** with results (or “No results”),
   - Provide a **bullet‑point explanation** of what it found.

---

## 🔒 Safety & Security

- A safety layer blocks potentially destructive commands: `DROP DATABASE/SCHEMA`, `ATTACH/DETACH`, `VACUUM`, `REINDEX`, arbitrary `PRAGMA` (except `table_info`), etc.
- The app defaults to **read operations**, but can execute writes if the model generates them. For production, consider:
  - Enforcing **read‑only** DB credentials
  - Adding an **allowlist** for SQL verbs
  - Implementing **role‑based** controls and audit logs

---

## 🧰 Troubleshooting

- **MySQL connect errors**: Verify host/port, credentials, and that your IP is allowed; check network/firewall/SSL settings.
- **“Connected but no tables found”**: Confirm the database name; ensure tables aren’t empty or hidden by permissions.
- **`.sql` import issues**: Some dumps include vendor‑specific features (triggers, procedures) not supported by SQLite; try exporting a schema‑and‑data‑only dump without routines.
- **Gemini API errors / timeouts**: Re‑try; ensure the key is valid and you have quota. The app retries lightweight failures automatically.
- **Syntax error executing SQL**: Inspect the **Generated SQL** block; adjust your question or run an exploratory `SELECT * ... LIMIT 5` first.

---

## 🗺 Roadmap (ideas)

- Add **OpenAI / other model** backends via a provider switch
- **Parameterized prompts** (strict table/column quoting, hard limits)
- **Result charts** and export (CSV/Parquet)
- **Dockerfile** and **Streamlit Community Cloud** template
- **User auth** and per‑session storage

---

## 📄 License

Choose a license for your repo (MIT, Apache‑2.0, etc.) and add a `LICENSE` file.

---

## 🙌 Acknowledgements

- [Streamlit]
- [Google Gemini Generative Language API]

---

## ⚠️ Disclaimer

This tool can generate and run SQL. Use **read‑only credentials** in shared/production environments. Review generated SQL before executing against critical systems.

