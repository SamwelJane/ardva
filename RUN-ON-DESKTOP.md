# Running Ad Solutions on your desktop

This runs the whole system on your own computer (Windows, macOS or Linux) with Docker: the database, the API, the
background worker and the web app. It is for trying the system and demonstrations, not for GMP use.

## What you need

- **Docker Desktop** (Windows or macOS) or Docker Engine with the Compose plugin (Linux), running.
  On Windows, use the WSL 2 option Docker Desktop offers.
- **Python 3** (only to make the settings file in step 2).
- An **authenticator app** on your phone (Microsoft Authenticator, Google Authenticator or similar). The system
  always asks for a code after the password.
- An internet connection for the first build (it downloads PostgreSQL, Python and Node packages), and about 4 GB of
  free disk space.

## 1. Unzip

Unzip `ardva-platform.zip` and open a terminal (PowerShell on Windows) in the `ardva-platform` folder. Every command
below is run from there.

## 2. Make the settings file

```bash
python deploy/make-env.py          # Windows: py deploy\make-env.py
```

This writes `deploy/.env` with random passwords and keys. Keep it private and keep it: the database and the stored
secrets depend on it.

## 3. Build and start

```bash
docker compose -f deploy/docker-compose.yml up --build -d
```

The first build takes about 5 to 15 minutes. When it finishes, the database is set up automatically (every reviewed
SQL migration is applied) and the app answers on **http://localhost:8080**. To watch progress or see an error:

```bash
docker compose -f deploy/docker-compose.yml ps
docker compose -f deploy/docker-compose.yml logs -f api
```

## 4. Make your Ardva staff account (the platform console)

```bash
docker compose -f deploy/docker-compose.yml run --rm api python -m app.cli create-staff --email you@example.com --name "Your Name"
```

Type a password of at least 14 characters when asked. The command prints an `otpauth://` link once: in your
authenticator app choose "enter a set-up key" and type the value after `secret=` (the account name is your email).

## 5. Create a demo company

The platform console's screens are not built yet, so use its API page in the browser:

1. Open **http://localhost:8080/api/docs** and find the **platform** section.
2. `POST /platform/v1/sign-in`: "Try it out", body `{"email": "you@example.com", "password": "…"}`, Execute.
3. `POST /platform/v1/mfa`: body `{"code": "123456"}` with the 6-digit code from your app.
4. `POST /platform/v1/tenants`: body

   ```json
   {"code": "DEMO", "name": "Demo Company (demo)", "is_demo": true,
    "admin_username": "admin.demo", "admin_full_name": "Admin, Demo (demo)", "admin_email": "admin@example.com"}
   ```

   The answer shows `admin_temporary_password` once. Copy it.

## 6. Sign in to the company

Open **http://localhost:8080** and sign in with company code `DEMO`, user name `admin.demo` and the temporary
password. You are asked to set up your authenticator (type the key shown into your app) and to choose a new password.

Then switch the modules on: **Administration → Module switches**, one module at a time, each with your signature.
The menu then lists each module with its screens.

## 7. Optional: demo records and training accounts

With the modules switched on:

```bash
# twelve months of labelled demo history, so the dashboards and reports have figures
docker compose -f deploy/docker-compose.yml run --rm api python -m app.cli demo-history --tenant DEMO --user admin.demo

# one trainee account per standard role (temporary passwords are printed once)
docker compose -f deploy/docker-compose.yml run --rm api python -m app.cli training-accounts --tenant DEMO --user admin.demo
```

Both refuse to run on a company that is not a demo company.

## Stopping, starting and starting over

```bash
docker compose -f deploy/docker-compose.yml stop        # stop; your data is kept
docker compose -f deploy/docker-compose.yml start       # start again
docker compose -f deploy/docker-compose.yml down -v     # remove everything, including the database and files
```

After `down -v` you may also delete `deploy/.env` and make a new one. Do not make a new `deploy/.env` while the old
database still exists: it would not accept the new passwords.

## If something goes wrong

- **Port 8080 is in use**: change `"8080:8080"` to `"8090:8080"` in `deploy/docker-compose.yml` and open
  http://localhost:8090.
- **`migrate` failed**: `docker compose -f deploy/docker-compose.yml logs migrate` shows the SQL error.
- **The code is refused**: the clocks of your computer and phone must be right to within about 30 seconds.
- **Locked out after five wrong passwords**: another administrator unlocks you; on a demo company it is quicker to
  start over (above).

## Developing with live reload

The database stays in Docker; the API and the web app run on your computer, so a saved change needs no image build.
You need Python 3.12 and Node 22 or later. Once (Windows PowerShell, from the project folder):

```powershell
python deploy\make-env.py          # only if deploy\.env does not exist
python -m venv venv                # only if there is no venv folder; use Python 3.12
venv\Scripts\python -m pip install -r backend\requirements.txt
npm --prefix frontend install
```

Then, each time:

```powershell
# the database, with its migrations; run it again after adding a migration
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml up --build -d migrate

# terminal 1: the API on port 8000; restarts when backend/app changes
venv\Scripts\python deploy\dev-api.py

# terminal 2: the web app; rebuilds when frontend/src changes, then refresh the browser
npm --prefix frontend run dev
```

Open **http://localhost:3000**. The database answers on `127.0.0.1:55432`, from this computer only. The worker does
not run in this set-up, and making PDFs needs the folder of the DejaVu Sans fonts in `ARDVA_PDF_FONT_DIR`.

## Developing without Docker

See `README.md`, "Running the checks": PostgreSQL 16, Python 3.12 with `backend/requirements-dev.txt`, and Node 22 for
the web app (`cd frontend && npm install && npm run build`).
