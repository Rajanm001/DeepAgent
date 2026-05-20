from __future__ import annotations

import uvicorn

from api.app import app
from core.config import settings

if __name__ == "__main__":
    uvicorn.run(app, host=settings.host, port=settings.port)
