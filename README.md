# 📖 Airbnb Guest Map

An interactive world map showing where your Airbnb guests come from. Automatically scans your Gmail for Airbnb booking confirmation emails, extracts guest hometowns, geocodes them, and plots them as pins on a zoomable map.

<img width="1244" height="729" alt="image" src="https://github.com/user-attachments/assets/4a8af7ce-647c-4aa3-a3e3-5e46be0349f0" />


## Features

- 🌍 Interactive world map (Leaflet.js + OpenStreetMap — no API keys required)
- 📧 Scans Gmail automatically for Airbnb booking confirmation emails
- 📍 Geocodes guest locations via Nominatim (free, no account needed)
- 🔒 Password-protected with HTTP Basic Auth
- ➕ Manually add guests by typing a city name
- 🗑️ Delete individual guest pins
- 💾 Persists data in SQLite across restarts

---

## Requirements

- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/install/)
- A Gmail account with [IMAP enabled](https://support.google.com/mail/answer/7126229)
- A [Gmail App Password](https://support.google.com/accounts/answer/185833) (requires 2-Step Verification to be on)

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/youruser/airbnb-guestmap.git
cd airbnb-guestmap
```

### 2. Configure your credentials

Copy the example env file and edit it:

```bash
cp .env.example .env
```

Open `.env` in your editor and fill in your Gmail address and App Password:

```env
GMAIL_USER=you@gmail.com
GMAIL_APP_PASSWORD='xxxx xxxx xxxx xxxx'
```

See [How to change the email address and App Password](#how-to-change-the-email-address-and-app-password) for details on generating an App Password.

### 3. Set a login password

Generate a new htpasswd entry (replace `yourpassword`):

```bash
openssl passwd -apr1 'yourpassword'
```

Open `frontend/htpasswd` and replace its contents with:

```
yourusername:$apr1$...the hash output from above...
```

See [How to change the username and password](#how-to-change-the-username-and-password) for more detail.

### 4. Start the app

```bash
docker compose up -d
```

The app will be available at **http://localhost:40085**

---

## How to change the email address and App Password

Gmail does not allow IMAP access with your regular password. You must use a **Gmail App Password**, which is a 16-character code generated specifically for this app.

### Generating an App Password

1. Go to your [Google Account](https://myaccount.google.com/)
2. Navigate to **Security → How you sign in to Google → 2-Step Verification** (must be enabled)
3. At the bottom of that page, click **App passwords**
4. Choose **Other (custom name)**, type `Airbnb Guest Map`, and click **Generate**
5. Copy the 16-character password shown (it will look like `xxxx xxxx xxxx xxxx`)

### Applying the new credentials

Edit `.env`:

```env
GMAIL_USER=you@gmail.com
GMAIL_APP_PASSWORD='xxxx xxxx xxxx xxxx'
```

Then restart the backend:

```bash
docker compose up -d backend
```

---

## How to specify which email folders to scan

By default the app scans **INBOX** and any folder whose name contains **"Archive (Faucher)"**. These are matched by plain-text substrings against the folder names reported by Gmail's IMAP server.

To change which folders are scanned, edit the `FOLDER_SUBSTRINGS` list near the top of `backend/app.py`:

```python
FOLDER_SUBSTRINGS = ["INBOX", "Archive (Faucher)"]
```

Each entry is a substring that is matched against your Gmail folder names. For example:

| You want to scan | Add this substring |
|---|---|
| All mail | `"All Mail"` |
| A label called "Airbnb" | `"Airbnb"` |
| Your inbox only | Remove all but `"INBOX"` |

> **Tip:** Folder names with special characters (stars, accented letters, etc.) are fine — matching is done on the name the server returns, so you only need a plain ASCII portion of the name that uniquely identifies it.

After editing, rebuild and restart the backend:

```bash
docker compose up -d --build backend
```

---

## How to change the username and password

Authentication is handled by nginx HTTP Basic Auth. The credentials live in `frontend/htpasswd`.

### Step 1 — Generate a new hashed password

```bash
openssl passwd -apr1 'yournewpassword'
```

This prints a hash like `$apr1$xxxxxxxx$yyyyyyyyyyyyyyyyyyyyyyy`.

### Step 2 — Update the htpasswd file

Open `frontend/htpasswd` and set it to a single line:

```
yourusername:$apr1$xxxxxxxx$yyyyyyyyyyyyyyyyyyyyyyy
```

Multiple users are supported — one per line:

```
alice:$apr1$...
bob:$apr1$...
```

### Step 3 — Restart the frontend

No rebuild needed since the file is mounted as a volume:

```bash
docker compose up -d frontend
```

---

## Project structure

```
airbnb-guestmap/
├── .env                        # Gmail credentials (never commit this)
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app.py                  # FastAPI: Gmail sync, geocoding, SQLite
├── frontend/
│   ├── index.html              # Leaflet map UI
│   ├── nginx.conf              # Reverse proxy + Basic Auth
│   └── htpasswd                # Login credentials
└── guest_data/                 # SQLite DB (created on first run)
```

---

## API endpoints

The backend exposes a simple REST API (proxied through nginx at `/api/`):

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/guests` | List all guests |
| `POST` | `/api/guests` | Add a guest manually `{"location": "Austin, TX", "guest_name": "Jane"}` |
| `DELETE` | `/api/guests/{id}` | Remove a guest |
| `POST` | `/api/sync` | Trigger a Gmail scan |

---

## License

MIT
