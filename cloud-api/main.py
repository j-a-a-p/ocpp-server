import asyncio
import os
import subprocess
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routes import residents, households, locations, cards, auth, charge_transactions, power_logs, charging_costs, charging_profiles, stations, settings, charging_now, backup
from routes import day_ahead as day_ahead_routes
from routes import pricing_strategies
from routes import analysis as analysis_routes
from day_ahead import run_daily_retrieval
from onboarding import run_offboarding
from sunshine import run_sunshine_retrieval

def run_flyway():
    """Run Flyway migrations before starting the app."""
    print("Running Flyway migrations...")
    result = subprocess.run(["flyway", "migrate"], capture_output=True, text=True)
    print(result.stdout)
    if result.returncode != 0:
        print("Flyway migration failed:", result.stderr)
        exit(1)

# Run Flyway before starting FastAPI
run_flyway()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs the daily retrieval of the day-ahead prices while the API runs. DAY_AHEAD_RETRIEVAL=0 turns it off.
    The sunshine forecast for the sunshine profile is kept up to date the same way. SUNSHINE_RETRIEVAL=0 turns that off."""
    retrieval = None
    if os.environ.get("DAY_AHEAD_RETRIEVAL", "1") != "0":
        retrieval = asyncio.create_task(run_daily_retrieval())
    sunshine_retrieval = None
    if os.environ.get("SUNSHINE_RETRIEVAL", "1") != "0":
        sunshine_retrieval = asyncio.create_task(run_sunshine_retrieval())
    # Cards that a resident added but did not use within 10 minutes are offboarded.
    offboarding = asyncio.create_task(run_offboarding())
    yield
    offboarding.cancel()
    if retrieval is not None:
        retrieval.cancel()
    if sunshine_retrieval is not None:
        sunshine_retrieval.cancel()

app = FastAPI(lifespan=lifespan)
app.include_router(residents.router)
app.include_router(households.router)
app.include_router(locations.router)
app.include_router(cards.router)
app.include_router(auth.router)
app.include_router(charge_transactions.router)
app.include_router(power_logs.router)
app.include_router(stations.router)
app.include_router(charging_costs.router)
app.include_router(day_ahead_routes.router)
app.include_router(pricing_strategies.router)
app.include_router(analysis_routes.router)
app.include_router(settings.router)
app.include_router(backup.router)
app.include_router(charging_now.router)
app.include_router(charging_profiles.router, prefix="/charging-profiles", tags=["charging-profiles"])
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # Change to "*" to allow all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allow all HTTP methods (GET, POST, PUT, DELETE, etc.)
    allow_headers=["*"],  # Allow all headers
)

if __name__ == "__main__":
    import uvicorn
    # Only the web server in front (Apache) talks to this port, so it listens on this machine only.
    # The Docker setup sets API_BIND_HOST=0.0.0.0, there the web server is another container.
    uvicorn.run(app, host=os.environ.get("API_BIND_HOST", "127.0.0.1"), port=8000)
