import json
import os
import sys
import time

# wait4 reports peak Linux RSS in KiB for this child. The build is outside the measurement.
started = time.monotonic()
pid = os.posix_spawn(sys.argv[1], sys.argv[1:], os.environ)
_, status, resources = os.wait4(pid, 0)
exit_code = os.waitstatus_to_exitcode(status)
print(json.dumps(dict(elapsed_s=round(time.monotonic() - started, 6),
                      peak_rss_kib=resources.ru_maxrss,
                      user_s=resources.ru_utime, system_s=resources.ru_stime,
                      exit_code=exit_code), sort_keys=True), flush=True)
sys.exit(exit_code)
