"""A notification centre without Windows, for the tests."""

import time


def note(i, app, name, title, body="", ago=0, **more):
    return {"id": i, "app": app, "name": name, "title": title, "body": body, "time": time.time() - ago, "launch": "", "kind": "foreground",
            "logo": "", "round": False, "image": "", **more}


class FakeCenter:
    allowed = True
    fails = False

    def __init__(self, items=None):
        self.items = list(items or [])
        self.done: list[tuple] = []
        self.quiet_on = False

    async def ids(self):
        if self.fails:
            raise OSError("broken")
        return [i["id"] for i in self.items] if self.allowed else None

    async def read(self):
        return [dict(i) for i in self.items]

    async def remove(self, ids):
        self.done.append(("remove", sorted(ids)))
        self.items = [i for i in self.items if i["id"] not in ids]

    async def clear(self, apps, ids):
        self.done.append(("clear", sorted(apps)))
        await self.remove(ids)

    def open(self, item):
        self.done.append(("open", item["id"]))
        return True

    def quiet(self):
        return self.quiet_on

    def set_quiet(self, on):
        self.quiet_on = on


class NoPictures:
    def __init__(self, pictures=None):
        self.pictures = pictures or {}  # app id -> address

    def url(self, app):
        return self.pictures.get(app, "")

    def stop(self):
        pass
