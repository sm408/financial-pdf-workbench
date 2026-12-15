"""Serve the HTML shells (workbench and Tinkerer)."""

import os
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .core import HERE, app


@app.get("/tinkerer")
def tinkerer_page():
    """Serve the Tinkerer page."""
    return FileResponse(os.path.join(HERE, "static", "tinkerer.html"))


@app.get("/")
def index():
    """Serve the main workbench page."""
    return FileResponse(os.path.join(HERE, "static", "index.html"))


app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
