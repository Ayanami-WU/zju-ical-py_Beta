import os

from server.app import create_app
from server.runtime import Application
from server.settings import Settings

if __name__ == "__main__":
    os.umask(0o077)
    try:
        settings = Settings.from_env()
        app = create_app(settings)
        Application(settings, app).run()
    except Exception as error:
        raise SystemExit(f"Service startup failed: {type(error).__name__}") from None
