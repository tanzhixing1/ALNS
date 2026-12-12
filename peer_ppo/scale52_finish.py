"""Write paired final table only once every planned job has finished."""
from pathlib import Path
import subprocess
import sys
import time

here=Path(__file__).resolve().parent
out=here/'scale52_calibrated'
while len(list(out.glob('*_*_*_*.json'))) < 180:
    if (out/'error.log').read_text(errors='replace').strip():
        sys.exit('Benchmark reported an error; no final table written.')
    time.sleep(30)
table=subprocess.check_output([sys.executable,str(here/'scale52_status.py')],text=True)
(out/'final_summary.txt').write_text(table,encoding='utf8')
