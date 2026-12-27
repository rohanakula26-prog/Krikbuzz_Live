"""Basic WebSocket smoke/load script: pip install websockets; python websocket_load.py 50"""
import asyncio,sys
import websockets
async def client(i):
    async with websockets.connect("ws://localhost:8000/ws?matchId=demo&since=0") as ws:
        try:
            for _ in range(10): await asyncio.wait_for(ws.recv(),timeout=40)
        except asyncio.TimeoutError: pass
async def main():
    n=int(sys.argv[1]) if len(sys.argv)>1 else 10
    await asyncio.gather(*(client(i) for i in range(n)))
if __name__=="__main__": asyncio.run(main())
