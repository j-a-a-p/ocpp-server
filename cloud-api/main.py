import os
import subprocess
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routes import residents, households, locations, cards, auth, charge_transactions, power_logs, charging_costs, charging_profiles, stations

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

app = FastAPI()
app.include_router(residents.router)
app.include_router(households.router)
app.include_router(locations.router)
app.include_router(cards.router)
app.include_router(auth.router)
app.include_router(charge_transactions.router)
app.include_router(power_logs.router)
app.include_router(stations.router)
app.include_router(charging_costs.router)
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
