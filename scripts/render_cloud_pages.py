"""Render every original PDF page for authenticated, engine-filtered source viewing."""
from pathlib import Path
import json,concurrent.futures
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pymupdf
from app.config import ROOT,MANUALS,MANUALS_DIR

def render(m):
    target=ROOT/'work/cloud-objects/private/pages'/m['id'];target.mkdir(parents=True,exist_ok=True)
    with pymupdf.open(MANUALS_DIR/m['file']) as pdf:
        for i,page in enumerate(pdf):
            dest=target/f'{i+1}.jpg'
            if not dest.exists():dest.write_bytes(page.get_pixmap(matrix=pymupdf.Matrix(1.6,1.6),alpha=False).tobytes('jpeg',jpg_quality=88))
        return {'manual':m['id'],'pages':len(pdf)}
if __name__=='__main__':
    with concurrent.futures.ProcessPoolExecutor(max_workers=2) as pool:
        for result in pool.map(render,MANUALS):print(json.dumps(result),flush=True)
