"""Only desktop tabs renew the startup grace period. The port bind elects one server."""
import asyncio
import socket
import time
import urllib.request
import webbrowser


class Desktop:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.enabled = True
        self.last = None
        self.stop = False
        self.busy = 0

    def beat(self):
        self.last = self.clock()

    def expired(self):
        return self.last is not None and self.clock() - self.last >= 120

    def should_stop(self, protected):
        return self.stop or (
            self.enabled and self.expired() and not self.busy and not protected()
        )

    async def watch(self, server, protected):
        while not server.should_exit:
            if self.should_stop(protected):
                server.should_exit = True
                return
            await asyncio.sleep(1)


desktop = Desktop()


def serve(app, settings, protected, ready=None):
    import uvicorn

    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((settings.host, settings.port))
            sock.listen(128)
        except OSError:
            url = f"http://127.0.0.1:{settings.port}"
            for _ in range(20):
                try:
                    with urllib.request.urlopen(url + "/api/desktop", timeout=1) as res:
                        if res.read(64) == b'"PhoneSync"':
                            webbrowser.open(url)
                            return
                        break
                except OSError:
                    time.sleep(.2)
            raise
        server = uvicorn.Server(uvicorn.Config(
            app, access_log=False, proxy_headers=False, timeout_graceful_shutdown=3
        ))

        async def run():
            desktop.beat()
            watcher = asyncio.create_task(desktop.watch(server, protected))
            try:
                await server.serve(sockets=[sock])
            finally:
                watcher.cancel()

        if ready:
            ready(settings.port)
        asyncio.run(run())
