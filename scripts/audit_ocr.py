"""Inspect all low-text pages and retain OCR as a separate reviewable sidecar."""
import json,hashlib
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pymupdf,tesserocr
from app.config import ROOT,MANUALS,MANUALS_DIR

def audit():
    result=[];outdir=ROOT/'work/low-page-review';outdir.mkdir(exist_ok=True)
    previous_path=Path('C:/Users/shulg/Documents/Codex/2026-11-23/obd-ml-json-ai-ml/work/pdf_audit.json')
    previous=json.loads(previous_path.read_text(encoding='utf-8')) if previous_path.exists() else []
    previous={m['file']:set(m['low_text_pages']) for m in previous}
    with tesserocr.PyTessBaseAPI(path=str(ROOT/'work/tessdata'),lang='rus') as api:
        for m in MANUALS:
            with pymupdf.open(MANUALS_DIR/m['file']) as pdf:
                for i,p in enumerate(pdf):
                    original=p.get_text(sort=True)
                    if len(original.strip())>=50 and i+1 not in previous.get(m['file'],set()):continue
                    pix=p.get_pixmap(matrix=pymupdf.Matrix(2.2,2.2),alpha=False)
                    image=pix.tobytes('png');dest=outdir/f"{m['id']}-{i+1}.png";dest.write_bytes(image)
                    api.SetImageBytes(pix.samples,pix.width,pix.height,3,pix.stride)
                    text=api.GetUTF8Text().strip();conf=api.MeanTextConf()
                    record={'manual_id':m['id'],'pdf_page':i+1,'original_text':original,'ocr_text':text,'mean_word_confidence':conf,'image':str(dest),'classification':'notes_or_blank' if 'ДЛЯ ЗАМЕТОК' in text or len(text)<12 else 'cover' if i==0 else 'illustration_or_scan','review_required':True}
                    result.append(record);print(m['id'],i+1,len(text),conf,flush=True)
    (ROOT/'data/ocr-review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Audit records:',len(result),flush=True)
if __name__=='__main__':audit()
