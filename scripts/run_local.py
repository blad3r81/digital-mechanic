"""Start the app and original mocks locally; never replaces an existing listener."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import httpx

ROOT=Path(__file__).resolve().parents[1]
(ROOT/'work').mkdir(exist_ok=True)
results=[]
for module,port,health in [('vendor.organizer_mock.mock_ml.app',8001,'/health'),('vendor.organizer_mock.mock_toir.app',8002,'/health'),('app.main',8000,'/api/health')]:
    with socket.socket() as sock:occupied=sock.connect_ex(('127.0.0.1',port))==0
    if occupied:
        results.append({'port':port,'status':'already occupied; not changed'})
        continue
    log=(ROOT/f'work/server-{port}.log').open('ab')
    process=subprocess.Popen([sys.executable,'-m','uvicorn',module+':app','--host','127.0.0.1','--port',str(port),'--no-access-log','--log-level','warning'],
        cwd=ROOT,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    with httpx.Client(trust_env=False,timeout=1) as client:
        for attempt in range(80):
            try:
                response=client.get(f'http://127.0.0.1:{port}'+health)
                if response.status_code==200:
                    results.append({'port':port,'pid':process.pid,'status':'ready'});break
            except httpx.HTTPError:pass
            if process.poll() is not None:raise RuntimeError(f'Server {port} failed; see work log')
            time.sleep(.1)
        else:raise RuntimeError(f'Server {port} startup timed out')
print(json.dumps(results))
