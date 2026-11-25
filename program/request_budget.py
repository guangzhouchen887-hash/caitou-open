"""In-process budget for requests that would contact a public data source."""
from collections import OrderedDict, deque
from contextvars import ContextVar
from math import ceil
from threading import Lock
from time import monotonic

client = ContextVar('upstream_client', default=None)


class Limited(RuntimeError):
    def __init__(self, delay):
        super().__init__('联网查询过于频繁，请稍后再试。')
        self.retry_after = max(1, ceil(delay))


class Budget:
    def __init__(self, minute=20, day=200, capacity=4096, clock=monotonic):
        self.minute, self.day, self.capacity, self.clock = minute, day, capacity, clock
        self.clients = OrderedDict()
        self.lock = Lock()

    def charge(self, address):
        if address is None:
            return
        with self.lock:
            now = self.clock()
            while self.clients and now-next(iter(self.clients.values()))[-1]>=86400:
                self.clients.popitem(last=False)
            events = self.clients.get(address)
            if events is None:
                if len(self.clients)>=self.capacity:
                    raise Limited(60)
                events = self.clients[address] = deque()
            while events and now-events[0]>=86400:
                events.popleft()
            if len(events)>=self.day:
                raise Limited(86400-now+events[0])
            if len(events)>=self.minute and now-events[-self.minute]<60:
                raise Limited(60-now+events[-self.minute])
            events.append(now)
            self.clients.move_to_end(address)


budget = Budget()


def charge():
    budget.charge(client.get())
