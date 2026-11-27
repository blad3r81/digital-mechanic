"""Exercise the actual local HTTP form without reading or writing real secrets."""
import importlib.util
from pathlib import Path
import threading

import httpx


def test_form_without_origin_and_csrf_rejection(monkeypatch):
    path=Path(__file__).resolve().parents[1]/'scripts/key_setup_server.py'
    import sys
    monkeypatch.syspath_prepend(str(path.parent))
    spec=importlib.util.spec_from_file_location('key_setup_test',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    saved=[]
    monkeypatch.setattr(module,'save',saved.append)
    server=module.ThreadingHTTPServer(('127.0.0.1',0),module.Handler)
    monkeypatch.setattr(module,'PORT',server.server_port)
    worker=threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{server.server_port}',trust_env=False) as client:
            page=client.get('/')
            assert page.status_code==200
            assert 'type="password"' in page.text
            rejected=client.post('/save',data={'key':'synthetic-credential-value','freemium':'on','csrf':'invalid'})
            assert rejected.status_code==400 and saved==[]
            accepted=client.post('/save',data={'key':'synthetic-credential-value','freemium':'on','csrf':module.TOKEN})
            assert accepted.status_code==200
            assert saved==[{'key':'synthetic-credential-value','freemium':True}]
            assert 'synthetic-credential-value' not in accepted.text
            cross_host=client.post('/save',headers={'Host':'external.example'},data={'csrf':module.TOKEN})
            assert cross_host.status_code==403
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
