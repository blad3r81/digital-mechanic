"""Temporary loopback-only key entry page. No key logging, external calls or assets."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
import secrets
from save_gigachat import save

HOST='127.0.0.1'
PORT=8766
ORIGIN=f'http://{HOST}:{PORT}'
TOKEN=secrets.token_urlsafe(32)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def page(self,body,status=200):
        content=('''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Ключ GigaChat — Цифровой механик</title><body><main><h1>Подключение GigaChat</h1>'''+body+'</main></body></html>').encode()
        self.send_response(status)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path!='/':return self.page('<p>Страница не найдена.</p>',404)
        self.page(f'''<p>Это локальная страница на вашем компьютере. Ключ сохраняется на диске D: и не отправляется внешним сервисам этой страницей.</p>
        <form action="/save" method="post" autocomplete="off">
        <input type="hidden" name="csrf" value="{TOKEN}">
        <p><label>Authorization Key<br><input type="password" name="key" size="55" minlength="20" maxlength="4096" autocomplete="off" required autofocus></label></p>
        <p>Щёлкните по полю и нажмите Ctrl+V. Вместо ключа появятся точки.</p>
        <p><label><input type="checkbox" name="freemium" required> В кабинете выбран бесплатный режим Freemium</label></p>
        <button type="submit">Сохранить ключ</button>
        </form><p>После сообщения об успешном сохранении напишите в чат «готово».</p>''')

    def do_POST(self):
        # Some embedded browsers omit/rewrite Origin on local form posts.
        # An unguessable per-process CSRF token plus an exact loopback Host
        # protects this endpoint without depending on that optional header.
        if self.path!='/save' or self.headers.get('Host')!=f'{HOST}:{PORT}':
            return self.page('<p>Запрос отклонён.</p>',403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=16384:raise ValueError()
            data=parse_qs(self.rfile.read(size).decode('utf-8'),max_num_fields=4)
            if not secrets.compare_digest(data.get('csrf',[''])[0],TOKEN):raise ValueError()
            save({'key':data.get('key',[''])[0],'freemium':data.get('freemium')==['on']})
        except Exception:
            return self.page('<p>Ключ не сохранён. Вернитесь назад и вставьте целиком Authorization Key; подтвердите Freemium.</p><p><a href="/">Вернуться к вводу</a></p>',400)
        self.page('<h2>Ключ сохранён</h2><p>Напишите в чат «готово». Доступ к API проверим отдельно.</p><p>Эту вкладку можно закрыть.</p>')

if __name__=='__main__':
    print('Local setup ready on 127.0.0.1:8766',flush=True)
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
