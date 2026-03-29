# Canvas AI

iMessage-style chat app that checks in on your coursework using Canvas data and a Groq LLM.

## Setup

**1. Clone and configure**

```bash
cp backend/.env.example backend/.env
# Fill in your credentials in backend/.env
```

**2. Install Python dependencies**

```bash
cd backend
pip3 install -r requirements.txt
```

**3. Run the backend**

```bash
cd backend
python3 main.py
```

This starts the Flask API on port 5001 and the scheduler (10am + 8pm ET check-ins).

**4. Open the frontend**

Open `index.html` directly in a browser, or serve via GitHub Pages. The API URL is hardcoded to `http://localhost:5001` in `app.js` — update it if deploying to a remote server.

## Environment variables

See `backend/.env.example` for all required variables. Key ones:

| Variable | Description |
|---|---|
| `CANVAS_ACCESS_TOKEN` | Canvas API token (Settings → New Access Token) |
| `CANVAS_COURSE_IDS` | Comma-separated course IDs |
| `GROQ_API_KEY` | Groq API key |
| `EMAIL_USERNAME` / `EMAIL_PASSWORD` | Gmail credentials (use an App Password) |
| `EMAIL_TO` | Where to send "you have a message" notifications |

## Optional: fire a check-in immediately

```bash
python3 main.py --checkin
```
