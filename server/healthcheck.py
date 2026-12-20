import sys
import time
from server import store

with store.db() as connection:
    row = connection.execute('SELECT heartbeat FROM worker WHERE id=1').fetchone()
sys.exit(0 if row and time.time() - row[0] < 15 else 1)
