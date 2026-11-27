"""Receives a secret only over stdin from the local setup window. No network."""
import json
import sys
import uuid
from pathlib import Path
from dotenv import dotenv_values, set_key

ROOT=Path(__file__).resolve().parents[1]

def save(data):
    if data.get('freemium') is not True:
        raise ValueError('Подтвердите бесплатный режим Freemium.')
    key=data.get('key','').strip()
    if key.lower().startswith('basic '):key=key[6:].strip()
    # Accept opaque provider credentials. Only the provider can validate a key;
    # do not reject a changed format based on guessed Base64 structure.
    if not 20 <= len(key) <= 4096 or any(c.isspace() for c in key) or not key.isascii():
        raise ValueError('Вставьте целиком Authorization Key из проекта GigaChat API.')
    private=ROOT/'data/secrets'
    private.mkdir(parents=True,exist_ok=True)
    target=private/('gigachat-'+uuid.uuid4().hex[:8]+'.env')
    target.touch(mode=0o600,exist_ok=False)
    set_key(str(target),'GIGACHAT_AUTH_KEY',key)
    env=ROOT/'.env'
    env.touch(exist_ok=True)
    settings={'MODEL_PROVIDER':'gigachat','MODEL_NAME':'GigaChat-3-Ultra',
              'MODEL_FREE_ONLY_CONFIRMED':'true','MODEL_FALLBACK':'',
              'GIGACHAT_CREDENTIALS_FILE':str(target)}
    previous=Path('D:/CodexProjects/contour/.env.local')
    certificate=dotenv_values(previous).get('GIGACHAT_CA_FILE') if previous.is_file() else None
    if certificate and Path(certificate).is_file():settings['GIGACHAT_CA_FILE']=certificate
    for name,value in settings.items():set_key(str(env),name,value)

if __name__=='__main__':
    try:
        save(json.load(sys.stdin))
        print('saved')
    except Exception:
        # Never echo a key or exception which could contain provider input.
        print('not_saved')
        sys.exit(1)
