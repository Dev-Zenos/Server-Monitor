# https://medium.com/@inandelibas/getting-started-with-fastapi-a-step-by-step-beginners-guide-c2c5b35014e9
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, status
from Utils import Better_Logging
from pydantic import BaseModel
import asyncio
from contextlib import asynccontextmanager
import time
import psutil
import json
import subprocess
import uuid
from datetime import datetime, timezone


#Have a possible schema for a fetch endpoint

SLEEP_TIME = 30
CACHED_STATS = {}
STATS_LOG_PATH = "./Logs/system_stats.jsonl"
CRAWL_JOBS: dict[str, dict] = {}
psutil.cpu_percent(interval=None, percpu=True) # warm up call


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        global SLEEP_TIME
        await websocket.accept()
        self.active_connections.append(websocket)
        Better_Logging.debug(f"Client connected: {websocket}")
        if SLEEP_TIME == 30 and len(self.active_connections) >= 1:
            SLEEP_TIME = 10

    def disconnect(self, websocket: WebSocket):
        global SLEEP_TIME
        self.active_connections.remove(websocket)
        Better_Logging.debug(f"Client disconnected: {websocket}")
        if SLEEP_TIME == 10 and len(self.active_connections) == 0:
            SLEEP_TIME = 30

    async def send_personal_message(self, data: dict, websocket: WebSocket):
        await websocket.send_json(data)

    async def broadcast(self, data: dict):
        dead_connections = []
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except Exception:
                dead_connections.append(connection)
        for connection in dead_connections:
            self.active_connections.remove(connection)
            Better_Logging.debug("Dead connection removed")

manager = ConnectionManager()

async def broadcaster_loop():
    while True:
        global SLEEP_TIME
        try:
            systemStats = getSystemStats()
            await manager.broadcast(systemStats)
        except Exception:
            Better_Logging.error("broadcaster_loop iteration failed", exc_info=True)
        await asyncio.sleep(SLEEP_TIME)

@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(broadcaster_loop())
    yield
    task.cancel()

def getSystemStats():
    cpuPerCore = psutil.cpu_percent(interval=None, percpu=True)
    memory = {
        "ram": psutil.virtual_memory()._asdict(),
        "swap": psutil.swap_memory()._asdict(),
    }
    disk = psutil.disk_usage('/')._asdict()
    diskIO = psutil.disk_io_counters()._asdict()
    network = psutil.net_io_counters()._asdict()
    upTime = time.time() - psutil.boot_time()

    
    systemStats = {
        "cpu_per_core": cpuPerCore,
        "memory": memory,
        "disk": disk,
        "diskIo": diskIO,
        "network": network,
        "uptime": upTime,
        "timeStamp": time.time()
    }
    CACHED_STATS.update(systemStats)

    with open(STATS_LOG_PATH, "a") as f:
        f.write(json.dumps(systemStats) + "\n")
    
    return systemStats

app = FastAPI(lifespan=lifespan)
@app.get("/")
async def readRoot():
    return {"message": "Hello, World!"}

@app.websocket("/ws/stats")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text() # Needed to detect socket disconnection
    except WebSocketDisconnect:
        manager.disconnect(websocket)
        
async def run_crawl_job(job_id: str, url: str, collection_name: str, depth: int):
    job = CRAWL_JOBS[job_id]
    job["status"] = "queued"  # will flip to "running" once flock is acquired inside crawl.sh

    proc = await asyncio.create_subprocess_exec(
        "/usr/local/bin/crawl", url, collection_name, str(depth),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    job["status"] = "running"
    job["pid"] = proc.pid

    stdout, stderr = await proc.communicate()
    job["finished_at"] = datetime.now(timezone.utc).isoformat()

    if proc.returncode != 0:
        job["status"] = "error"
        job["error"] = stderr.decode(errors="replace")
    else:
        job["status"] = "done"
        job["output"] = stdout.decode(errors="replace")

@app.post("/web-crawl/")
async def web_crawl(url: str, collection_name: str, depth: int = 0):
    job_id = str(uuid.uuid4())
    CRAWL_JOBS[job_id] = {
        "status": "pending",
        "url": url,
        "collection_name": collection_name,
        "depth": depth,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    asyncio.create_task(run_crawl_job(job_id, url, collection_name, depth))
    return {"message": "Crawl queued", "job_id": job_id}

@app.get("/crawl-status/{job_id}")
async def crawl_status(job_id: str):
    job = CRAWL_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown job_id")
    return job

@app.get("/crawl-status/")
async def all_crawl_statuses():
    return CRAWL_JOBS

   
@app.get("/stats")
async def get_cached_stats():
    return CACHED_STATS