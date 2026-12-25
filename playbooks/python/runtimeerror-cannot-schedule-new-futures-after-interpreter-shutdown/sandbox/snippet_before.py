import concurrent.futures as cf
import threading
import time

pool = cf.ThreadPoolExecutor(max_workers=1)

def worker():
    time.sleep(0.05)                       # main returns before this submit
    print(pool.submit(abs, -2).result())

t = threading.Thread(target=worker)
t.start()                                  # no t.join()
