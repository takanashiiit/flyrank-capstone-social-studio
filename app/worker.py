import os
import time
from app.database import create_db_and_tables
from app.publish_service import recover_stuck_slots, run_due_slots
POLL_SECONDS = int(os.getenv("WORKER_POLL_SECONDS", "5"))
def main():
    create_db_and_tables()
    recovered = recover_stuck_slots()
    print(f"worker started, recovered {recovered} stuck slot(s)", flush=True)
    while True:
        attempted = run_due_slots()
        if attempted:
            print(f"attempted {attempted} slot(s)", flush=True)
        time.sleep(POLL_SECONDS)
if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("worker stopped", flush=True)
