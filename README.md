# TikTok LIVE Auction Leaderboard

A full-stack FastAPI app that powers a TikTok LIVE auction overlay with per-user workspaces, authentication, WebSocket updates, and a modern OBS-ready leaderboard.

## Features
- Admin/user authentication with bcrypt hashing and secure sessions.
- Admin-created accounts from environment-seeded admin user.
- Per-user workspaces with unique overlay tokens.
- TikTokLive listener per workspace with auto-reconnect and streak-safe gift counting.
- 2-minute round control, 30-second live delay reveal, winner animation.
- Admin test mode toggle that unlocks fake gift injection and overlay TEST MODE banner.
- WebSocket overlay with neon-styled leaderboard, timer glow, red delay pill, and winner popup.
- Render-compatible deployment (`render.yaml`).

## Project Structure
```
├── main.py
├── app
│   ├── auth.py
│   ├── db.py
│   ├── models.py
│   ├── state.py
│   └── tiktok_worker.py
├── templates
│   ├── admin.html
│   ├── dashboard.html
│   └── login.html
├── static
│   ├── main.js
│   └── style.css
├── web
│   ├── overlay.css
│   ├── overlay.html
│   └── overlay.js
├── requirements.txt
├── render.yaml
└── README.md
```

## Getting Started
1. **Environment**
   - Python 3.11+
   - Set required env vars:
     - `ADMIN_EMAIL`
     - `ADMIN_PASSWORD`
     - `SECRET_KEY` (random string)
2. **Install**
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. **Run locally**
   ```bash
   uvicorn main:app --host 0.0.0.0 --port 8000
   ```
   Visit `http://localhost:8000/login` and sign in with the admin credentials. Create additional users from the Admin panel.
4. **Overlay**
   - Each user gets a workspace token. The overlay URL is shown on the dashboard as `/overlay/{token}`. Add it to OBS as a browser source (1920x1080, transparent background).
5. **Round flow**
   - Save TikTok username → Connect → Start Round. Gifts count for 2 minutes, then a 30s live-delay countdown runs, then the winner is revealed with animation.
6. **Test mode**
   - Admin can enable per user. Users with test mode see a fake gift form and the overlay displays a “TEST MODE” banner.

## Deployment on Render
- Uses `render.yaml` with the start command `uvicorn main:app --host 0.0.0.0 --port $PORT`.
- Environment variables are marked as `sync: false`; set them in the Render dashboard.

## Security Notes
- No passwords are hardcoded; admin user is seeded from environment variables at startup.
- Passwords are hashed with bcrypt via `passlib`.
- Sessions use `SECRET_KEY` (configure in production) and secure cookie settings compatible with Render HTTPS.

## TikTok Integration
- Powered by `TikTokLive`. The worker auto-reconnects and uses `repeat_count` tracking to avoid double-counting gift streaks.

## Testing
- Run FastAPI with uvicorn; manual end-to-end verification recommended for TikTok connectivity and OBS overlay rendering.
