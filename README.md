# DejaVu Log

An IT & App Crash "Deja Vu" triage helper built with **Python**, **Streamlit**, **Hindsight** (`retain`, `recall`, `reflect`), and **Groq** (`llama-3.3-70b-versatile`, fallback `openai/gpt-oss-120b`).

Instead of repeating failed mitigation steps during production incidents, DejaVu Log matches incoming crash logs against historical outages, flags dead-end fixes to avoid, surfaces exact copyable remediation commands, and updates memory live from triage feedback.

## How Hindsight Memory Drives Triage

1. **`retain` (Incident & Feedback Ingestion):**
   - Stores resolved incidents (`INC-2041`, `INC-2058`, etc.) with service name, error signature, root cause, **dead-end fixes that failed**, and **verified fix commands**.
   - Live feedback buttons (**Mark Fix Worked** / **Mark Fix Failed**) immediately call `retain` so new dead-ends or verified wins update the memory bank in real time.
2. **`recall` (Deja Vu Matching):**
   - Retrieves historical incident context matching an incoming stack trace or crash log, then synthesizes a structured triage report via Groq (`llama-3.3-70b-versatile`, fallback `openai/gpt-oss-120b`).
3. **`reflect` (Cross-Incident Patterns):**
   - Synthesizes recurring rules and anti-patterns across incidents (such as connection-pool exhaustion under traffic bursts or replica scale-out amplifying DB lock deadlocks).

If `HINDSIGHT_API_KEY` or `GROQ_API_KEY` are not set, the app runs cleanly in **Local Fallback Mode** using `incident_memory_store.json` and deterministic similarity matching for offline testing.

## Environment Variables

Set these in your shell (or a `.env` file in the project root):

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `HINDSIGHT_API_KEY` | For live Hindsight | `""` | Hindsight Cloud or self-hosted API key |
| `HINDSIGHT_BANK_ID` | Optional | `dejavu-log-incidents` | Isolated Hindsight memory bank ID |
| `HINDSIGHT_BASE_URL` | Optional | `https://api.hindsight.ai` | Hindsight server URL |
| `GROQ_API_KEY` | For live Groq | `""` | Groq API key for `llama-3.3-70b-versatile` / `openai/gpt-oss-120b` |
| `SUPABASE_URL` | For authentication | `""` | Supabase project URL (e.g. `https://<ref>.supabase.co`) |
| `SUPABASE_PUBLISHABLE_KEY` | For authentication | `""` | Supabase modern publishable key (`SUPABASE_ANON_KEY` also supported) |
| `APP_BASE_URL` | Optional | `http://localhost:8501` | Redirect URL after OAuth / email verification / reset |
| `SUPABASE_SSO_DOMAIN` | Optional | `""` | Enterprise SSO domain (if SAML/OIDC is configured) |

## Authentication Setup (Supabase + Google & GitHub OAuth)

1. Create a project at [supabase.com](https://supabase.com) and copy **Project URL** (`SUPABASE_URL`) and **Publishable Key** (`SUPABASE_PUBLISHABLE_KEY`) into `.env` (see `.env.example`). Never put `SUPABASE_SECRET_KEY`, `service_role`, or OAuth client secrets in frontend code.
2. In **Supabase Dashboard → Authentication → URL Configuration**:
   - Set **Site URL** to `http://localhost:8501`
   - Add `http://localhost:8501` and `http://localhost:8501/**` to **Redirect URLs**.
3. **Google OAuth:**
   - In Google Cloud Console → **APIs & Services → Credentials → OAuth 2.0 Client ID** (Web application), add `https://<your-project-ref>.supabase.co/auth/v1/callback` as an Authorized Redirect URI.
   - Paste the Google **Client ID** and **Client Secret** into **Supabase Dashboard → Authentication → Providers → Google** and enable it.
4. **GitHub OAuth:**
   - In GitHub → **Settings → Developer settings → OAuth Apps**, set Authorization callback URL to `https://<your-project-ref>.supabase.co/auth/v1/callback`.
   - Paste the GitHub **Client ID** and **Client Secret** into **Supabase Dashboard → Authentication → Providers → GitHub** and enable it.
5. **Email/Password & Password Reset:** Enabled by default in Supabase Auth under **Authentication → Providers → Email**.

## Setup & Run

```powershell
pip install -r requirements.txt
python -m streamlit run app.py
```

*(Using `python -m streamlit` works even if Python's `Scripts` folder is not on your Windows `PATH`.)*

### Setting Keys in PowerShell (Optional for Live Mode)

```powershell
$env:HINDSIGHT_API_KEY="your_hindsight_key"
$env:HINDSIGHT_BANK_ID="dejavu-log-incidents"
$env:GROQ_API_KEY="your_groq_key"
streamlit run app.py
```

## Project Structure

- `app.py` — Streamlit workspace (`Check Error`, `Match`, `Sandbox`, `Result & Memory`, `Saved Incidents`, `Profile`) protected by Supabase Auth.
- `auth_service.py` — Supabase Auth client (PKCE Google/GitHub OAuth, Email/Password, Forgot Password, server-side opaque session management).
- `memory_brain.py` — Hindsight (`aretain`, `arecall`, `areflect`) + Groq (`llama-3.3-70b-versatile` / `openai/gpt-oss-120b`) wrapper with offline fallback.
- `sample_incidents.py` — Multi-service sample outage records and incoming crash log presets.
- `.env.example` — Environment variable template.
- `requirements.txt` — Python dependencies.
