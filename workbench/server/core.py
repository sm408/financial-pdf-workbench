"""FastAPI app construction, lifespan (DB init, job worker) and router registration."""

import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from workbench.core import db
from workbench.core import jobs
from workbench.api import entities as entities_api
from workbench.api import finance as finance_api
from workbench.api import ingest as ingest_api
from workbench.api import insights as insights_api
from workbench.api import platform as export_api
from workbench.api import scan as scan_api
from workbench.api import tools as tools_api


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MAX_BYTES = 100 * 1024 * 1024


@asynccontextmanager
async def lifespan(_):
    """App lifespan: initialise the database and start the job worker."""
    db.init()
    jobs.start()
    yield


app = FastAPI(title="Financial PDF Workbench", lifespan=lifespan)
app.include_router(tools_api.router)
app.include_router(finance_api.router)
app.include_router(entities_api.router)
app.include_router(ingest_api.router)
app.include_router(insights_api.router)
app.include_router(export_api.router)
app.include_router(scan_api.router)
