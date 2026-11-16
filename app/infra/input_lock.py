"""Short, reentrant input-reference transactions across local app instances."""
import threading
import time
from ..napcat.locking import Lease


class InputLock:
    def __init__(self,path):
        self.local = threading.RLock()
        self.lease = Lease(path)
        self.depth = 0

    def __enter__(self):
        self.local.acquire()
        try:
            if self.depth == 0:
                while not self.lease.acquire():
                    time.sleep(.02)
            self.depth += 1
            return self
        except BaseException:
            self.lease.release()
            self.local.release()
            raise

    def __exit__(self,*args):
        self.depth -= 1
        if self.depth == 0:
            self.lease.release()
        self.local.release()
