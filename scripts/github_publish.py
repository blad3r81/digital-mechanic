"""Reuse Git Credential Manager in memory; never display its access token."""
import json,subprocess,sys
import httpx
ROOT='D:/DigitalMechanic'
def credential():
    r=subprocess.run(['git','credential','fill'],input='protocol=https\nhost=github.com\n\n',capture_output=True,text=True,check=True)
    return dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
if __name__=='__main__':
    cred=credential()
    with httpx.Client(headers={'Authorization':'Bearer '+cred['password'],'Accept':'application/vnd.github+json'},timeout=30) as c:
        u=c.get('https://api.github.com/user');u.raise_for_status();login=u.json()['login'];print('GitHub account:',login)
        name='digital-mechanic';url=f'https://api.github.com/repos/{login}/{name}';r=c.get(url)
        if r.status_code==404:
            r=c.post('https://api.github.com/user/repos',json={'name':name,'description':'Цифровой механик — AI-агент для трека «Цифровой аватар», ИИкузница','private':False,'auto_init':False});r.raise_for_status()
        else:r.raise_for_status()
        repo=r.json();print('Repository:',repo['html_url'],'public:',not repo['private'])
        subprocess.run(['git','remote','add','origin',repo['clone_url']],cwd=ROOT,capture_output=True)
        if '--push' in sys.argv:subprocess.run(['git','push','-u','origin','main'],cwd=ROOT,check=True)
