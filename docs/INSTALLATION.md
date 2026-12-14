# Installation and startup on Windows

For a person who sets up ThreatPlatform on a Windows 10 or 11 computer. No administrator rights are needed, except for the optional Npcap driver.

## What you need

| Item | Version | Notes |
| --- | --- | --- |
| Python | 3.11, 64-bit | With the `py` launcher, from <https://www.python.org> |
| Node.js | 20.9 or newer | From <https://nodejs.org>. Tested with 25.9.0 |
| PostgreSQL binaries | Tested with 19 | See [PostgreSQL](#postgresql). An existing PostgreSQL service is not touched |
| Memory | 16 GB recommended | A training job may use up to 4 GB |
| Disk | About 6 GB | Packages, dataset (1 GB), models (442 MB) and the database |
| Browser | A current Edge, Chrome or Firefox | Tested in Edge |
| Npcap (optional) | From <https://npcap.com> | Only for live capture. Its installer needs administrator rights |

## First installation

Open PowerShell in the project folder (the one that contains `backend`, `frontend` and `scripts`).

1. Put the dataset at `datasets\cic-collection.parquet`. It is not in Git. [DATASET_INVENTORY.md](DATASET_INVENTORY.md) has its size and SHA-256.
2. Run the setup. It can be repeated without loss.

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
   ```

   It creates `.venv`, installs the packages, creates the database cluster and `.env`, updates the database and builds the web interface.
   Packages are downloaded, so the first run needs the internet. Afterwards the platform works offline.
3. Add the models, see [Model files](#model-files).

## Start and stop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1      # database, API and web interface; opens the browser
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1       # API and web interface
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1 -Database     # PostgreSQL as well
```

| Part | Address |
| --- | --- |
| Web interface | <http://127.0.0.1:3000> |
| API | <http://127.0.0.1:8000/api/v1> |
| API description | <http://127.0.0.1:8000/docs> |
| PostgreSQL | 127.0.0.1:5433 |

- `start.ps1 -Service backend` or `-Service frontend` starts one part. `-NoBrowser` does not open the browser.
- `stop.ps1` refuses while a job runs. `-Force` stops anyway; the job is then marked as failed.
- The output of both servers is in `storage\logs`.
- After a change in `frontend`, run `npm run build` there, or use `npm run dev` while developing.

## PostgreSQL

`scripts\db.ps1` runs a private PostgreSQL cluster in `storage\postgres`, separate from any installed PostgreSQL service.

| Command | Effect |
| --- | --- |
| `scripts\db.ps1 init` | Creates the cluster, the user, the database and `.env` with a random password. First time only |
| `scripts\db.ps1 start`, `stop`, `status` | Controls the server |
| `scripts\db.ps1 backup` | Writes a dump to `storage\backups` |
| `scripts\migrate.ps1` | Makes a backup if the structure is out of date, then updates it |

The scripts use the newest version in `C:\Program Files\PostgreSQL`. Set the environment variable `PG_BIN` to the `bin` folder if yours is elsewhere.

To use another PostgreSQL server, create an empty database there and set `TP_DATABASE_URL` in `.env`.

## Settings and secrets

All settings are in `.env` in the project folder. [.env.example](../.env.example) lists them with their defaults.

- `.env` contains the database password. Git ignores it. Never commit, send or show it.
- The password of the database administrator is in `storage\postgres\superuser_password.txt`. Git ignores it too.
- Back up `.env` together with `storage`. Without the password, the database cluster cannot be opened by the platform.
- The platform uses no other passwords and no keys of online services.

## Only on this computer

The API, the web interface and PostgreSQL listen on 127.0.0.1. The platform has **no login**, so do not change these addresses and do not forward the ports.
The API also rejects requests with a foreign host name, and browser pages from other origins.

## Model files

The platform needs two things that belong together:

- the files in `storage\models` (27 models, 442 MB)
- the database records with their SHA-256. A file whose hash differs is not loaded.

Neither is in Git. There are two ways to get them on a new computer:

| Way | Steps |
| --- | --- |
| Copy | Stop everything with `stop.ps1 -Database`. Copy `storage`, `.env` and `datasets` to the new computer, then run `setup.ps1`. The PostgreSQL major version must be the same |
| Train again | Follow [Reproduce training](PHASE_2_HANDOVER.md#reproduce-training-and-inference). Plan several hours. Results can differ slightly |

Without models, uploads and profiles work, but nothing can be scored. Only load model files that you trust: they are Python pickles.

## Demonstration data

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.demo          # writes the files to the folder demo
..\.venv\Scripts\python.exe -m app.demo load     # loads two of them; the API must run
```

See [MIDTERM_DEMO_GUIDE.md](MIDTERM_DEMO_GUIDE.md).

## Problems

| Message or symptom | What to do |
| --- | --- |
| "running scripts is disabled on this system" | Start the script with `powershell -ExecutionPolicy Bypass -File` as shown above |
| "Port 8000 is used by another program" | Close that program, or run `stop.ps1` if it is an older ThreatPlatform |
| "A database cluster exists, but .env with its password is missing" | Restore `.env` from your backup |
| The web interface says that the backend does not answer | Run `start.ps1 -Service backend`. Then read `storage\logs\backend.err.log` |
| The server refuses to start because of the database revision | Run `scripts\migrate.ps1` |
| "Live capture needs the Npcap driver" | Install Npcap, then restart the API. Everything else works without it |
| A job waits for a long time | One job runs at a time. The button at the top right ("Ready" when nothing runs) lists them |

## Not tested

`setup.ps1` was run on the development computer, where Python packages and the database already existed. The update of an empty database was tested separately.
A first installation on a fresh computer was not tested.
