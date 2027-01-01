"""Runs the API on this computer, restarting when backend/app changes. Development only.

    venv\\Scripts\\python deploy\\dev-api.py

The database is the one of docker-compose.yml with docker-compose.dev.yml; its passwords and the keys come from
deploy/.env. A setting already in the environment wins over the one made here.
"""

import argparse
import os
from pathlib import Path

import uvicorn
from watchfiles import DefaultFilter, run_process

ROOT = Path(__file__).resolve().parent.parent


def serve(port: int) -> None:
    uvicorn.run("app.main:create_app", factory=True, host="127.0.0.1", port=port, app_dir=".")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--env-file", type=Path, default=ROOT / "deploy" / ".env")
    args = parser.parse_args()
    if not args.env_file.exists():
        parser.error(f"{args.env_file} is missing; make it with: python deploy/make-env.py")
    lines = args.env_file.read_text(encoding="utf-8").splitlines()
    env = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))

    database = f"127.0.0.1:{os.environ.get('ARDVA_DEV_DB_PORT', '55432')}/ardva"
    settings = {
        "ARDVA_ENVIRONMENT": "development",
        "ARDVA_DATABASE_URL": f"postgresql+psycopg://ardva_app:{env['ARDVA_APP_PASSWORD']}@{database}",
        "ARDVA_PLATFORM_DATABASE_URL": f"postgresql+psycopg://ardva_platform:{env['ARDVA_PLATFORM_PASSWORD']}@{database}",
        "ARDVA_SECRET_BOX_KEY": env["ARDVA_SECRET_BOX_KEY"],
        "ARDVA_BADGE_PEPPER": env["ARDVA_BADGE_PEPPER"],
        "ARDVA_COOKIE_SECURE": "false",
        "ARDVA_PUBLIC_URL": "http://localhost:3000",
        "ARDVA_FILE_STORAGE_DIR": str(ROOT / ".devdata" / "files"),
    }
    fonts = ROOT / ".devdata" / "fonts"  # DejaVu, which the PDFs embed; Linux has it as a package
    if (fonts / "DejaVuSans.ttf").is_file():
        settings["ARDVA_PDF_FONT_DIR"] = str(fonts)
    for name, value in settings.items():
        os.environ.setdefault(name, value)

    os.chdir(ROOT / "backend")
    # Not uvicorn's own reload: on Windows it can wait for the next request before it restarts, and it skips .sql files.
    run_process("app", target=serve, args=(args.port,), watch_filter=DefaultFilter(),
                callback=lambda changes: print(f"Restarting: {', '.join(sorted(path for _, path in changes))}", flush=True))


if __name__ == "__main__":
    main()
