"""Download supplied organizer resources locally, validate MD5, extract only mock data."""
import hashlib,io,json,zipfile
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
PUBLIC='https://disk.yandex.ru/d/QdAA8p4m0ySe8Q'
def main():
    (ROOT/'data/manuals').mkdir(parents=True,exist_ok=True)
    with httpx.Client(timeout=180,follow_redirects=True) as client:
        r=client.get('https://cloud-api.yandex.net/v1/disk/public/resources',params={'public_key':PUBLIC,'limit':100});r.raise_for_status()
        for m in r.json()['_embedded']['items']:
            name=m['name']
            if not name.endswith(('.pdf','.zip')):continue
            target=ROOT/'data/manuals'/name if name.endswith('.pdf') else ROOT/'data'/name
            if target.exists() and hashlib.md5(target.read_bytes()).hexdigest()==m['md5']:print('Verified:',name);continue
            response=client.get(m['file']);response.raise_for_status();data=response.content
            if hashlib.md5(data).hexdigest()!=m['md5']:raise RuntimeError('Organizer checksum mismatch: '+name)
            if target.exists():raise RuntimeError('Existing differing file was not replaced: '+str(target))
            target.write_bytes(data);print('Downloaded and verified:',name)
        archive=next((ROOT/'data').glob('neurodvs_hackathon_mock_*.zip'))
        with zipfile.ZipFile(archive) as z:
            for name in ('vehicles.json','fault_types.json'):
                matches=[n for n in z.namelist() if n.endswith('/data/'+name) or n=='data/'+name]
                if len(matches)!=1:raise RuntimeError('Unexpected archive data layout: '+name)
                dest=ROOT/'vendor/organizer_mock/data'/name;dest.parent.mkdir(parents=True,exist_ok=True)
                content=z.read(matches[0]);json.loads(content)
                if dest.exists() and dest.read_bytes()!=content:raise RuntimeError('Existing differing data was not replaced.')
                dest.write_bytes(content)
    print('All six manuals and original synthetic data are available locally. No credentials used.')
if __name__=='__main__':main()
