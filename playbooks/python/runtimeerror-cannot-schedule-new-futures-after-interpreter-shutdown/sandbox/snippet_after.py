import concurrent.futures as cf
import threading
import time

pool = cf.ThreadPoolExecutor(max_workers=1)

def worker():
    time.sleep(0.05)                       # main waits for this submit
    print(pool.submit(abs, -2).result())   # prints 2

t = threading.Thread(target=worker)
t.start()
t.join()                                   # main waits for the worker before returning
pool.shutdown(wait=True)
