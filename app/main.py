from __future__ import annotations
import os, json, secrets, hashlib, hmac, asyncio, threading, time, subprocess, urllib.request, urllib.parse, mimetypes
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, Request, Form, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from app.config import Settings, CONFIG_FILE, ROOT
from backup_engine.engine import run_backup

app=FastAPI(title='ITPanel Backup',version='0.2.0',docs_url=None,redoc_url=None)
settings=Settings.load()
app.add_middleware(SessionMiddleware,secret_key=settings.session_secret or 'SET_SESSION_SECRET_BEFORE_EXPOSURE',https_only=os.getenv('ITPB_COOKIE_SECURE','1')=='1',same_site='strict',max_age=3600)
app.mount('/static',StaticFiles(directory=str(Path(__file__).parent/'static')),name='static')
LOGIN_ATTEMPTS={}; LOGIN_GUARD=threading.Lock()
LOCK=threading.Lock(); STATE={'running':False,'job_id':None,'started_at':None,'progress':'Idle','last_result':None,'last_error':None,'history':[]}

def password_ok(password):
    stored=settings.admin_password_hash
    if not stored: return False
    try:
        algo,salt,expected=stored.split('$',2)
        actual=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),310000).hex()
        return hmac.compare_digest(actual,expected)
    except Exception: return False

def require_auth(request):
    if not request.session.get('auth'): raise HTTPException(401,'Authentication required')

def run_job(job_id):
    if not LOCK.acquire(blocking=False): return
    STATE.update(running=True,job_id=job_id,started_at=datetime.now(timezone.utc).isoformat(),progress='Starting',last_error=None)
    try:
        result=run_backup(settings,job_id,lambda s: STATE.update(progress=s))
        STATE['last_result']=result; STATE['history'].insert(0,{'job_id':job_id,'created_at':datetime.now(timezone.utc).isoformat(),'health':result['report']['health'],'archive':result['archive'],'size':result['raw_size'],'checks':len(result['report']['checks'])})
        STATE['history']=STATE['history'][:50]
        if settings.telegram_bot_token and settings.telegram_chat_id:
            try: telegram_deliver(result['archive'],result['report'])
            except Exception as e: STATE['last_error']='Telegram delivery failed: '+str(e)
    except Exception as e: STATE['last_error']=f'{type(e).__name__}: {e}'; STATE['progress']='Failed'
    finally: STATE['running']=False; LOCK.release()

def telegram_deliver(path,report):
    # sendDocument is limited by Telegram Bot API; reject oversized files explicitly.
    p=Path(path); limit=49*1024*1024
    if p.stat().st_size>limit: raise RuntimeError(f'Encrypted archive is {p.stat().st_size} bytes; exceeds conservative 49 MiB Bot API upload cap. Configure remote Bot API server or chunk transport.')
    boundary='----ITPB'+secrets.token_hex(12); fields={'chat_id':settings.telegram_chat_id,'caption':f"ITPanel Backup {report['health']} | {report['created_at']}"}
    body=bytearray()
    for k,v in fields.items(): body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n').encode())
    body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{p.name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()); body.extend(p.read_bytes()); body.extend((f'\r\n--{boundary}--\r\n').encode())
    req=urllib.request.Request(f'{settings.telegram_api_base}/bot{settings.telegram_bot_token}/sendDocument',data=bytes(body),headers={'Content-Type':f'multipart/form-data; boundary={boundary}'})
    with urllib.request.urlopen(req,timeout=300) as r:
        data=json.loads(r.read())
        if not data.get('ok'): raise RuntimeError('Telegram sendDocument returned ok=false')
    text=f"ITPanel-Backup health: {report['health']}\n"
    text+='\n'.join(f"{x['status']} — {x['name']}: {x['detail'][:220]}" for x in report['checks'])
    payload=urllib.parse.urlencode({'chat_id':settings.telegram_chat_id,'text':text[:3900]}).encode()
    req=urllib.request.Request(f'{settings.telegram_api_base}/bot{settings.telegram_bot_token}/sendMessage',data=payload)
    with urllib.request.urlopen(req,timeout=60) as r:
        if not json.loads(r.read()).get('ok'): raise RuntimeError('Telegram health report returned ok=false')

@app.middleware('http')
async def security_headers(request, call_next):
    if request.method in {'POST','PUT','PATCH','DELETE'} and request.headers.get('origin'):
        from urllib.parse import urlsplit
        origin=urlsplit(request.headers['origin'])
        if origin.netloc.lower()!=request.headers.get('host','').lower(): raise HTTPException(403,'Cross-origin request rejected')
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
    response.headers['Cache-Control']='no-store'
    return response

@app.get('/healthz')
def healthz(): return {'ok':True,'version':app.version,'running':STATE['running']}

@app.get('/login',response_class=HTMLResponse)
def login_page(): return (Path(__file__).parent/'templates'/'login.html').read_text()

@app.post('/login')
def login(request:Request,username:str=Form(...),password:str=Form(...)):
    ip=request.client.host if request.client else 'unknown'; now=time.time()
    with LOGIN_GUARD:
        attempts=[t for t in LOGIN_ATTEMPTS.get(ip,[]) if now-t<900]
        if len(attempts)>=5: raise HTTPException(429,'Too many login attempts. Try again in 15 minutes.')
        if username!=settings.admin_username or not password_ok(password):
            attempts.append(now); LOGIN_ATTEMPTS[ip]=attempts; raise HTTPException(401,'Invalid credentials')
        LOGIN_ATTEMPTS.pop(ip,None)
    request.session.clear(); request.session['auth']=True
    return RedirectResponse('/',status_code=303)

@app.post('/logout')
def logout(request:Request): request.session.clear(); return RedirectResponse('/login',status_code=303)

@app.get('/',response_class=HTMLResponse)
def dashboard(request:Request):
    if not request.session.get('auth'): return RedirectResponse('/login',status_code=303)
    return (Path(__file__).parent/'static'/'index.html').read_text()

@app.get('/api/status')
def status(request:Request):
    require_auth(request)
    return {k:v for k,v in STATE.items() if k not in ('last_result',)} | {'last_result':STATE['last_result']}

@app.post('/api/backup')
def create_backup(request:Request,background:BackgroundTasks):
    require_auth(request)
    if STATE['running']: raise HTTPException(409,'A backup job is already running')
    job=secrets.token_hex(8); background.add_task(run_job,job); return {'accepted':True,'job_id':job}

@app.get('/api/config')
def get_config(request:Request):
    require_auth(request)
    return {'bind_host':settings.bind_host,'bind_port':settings.bind_port,'panel_app_dir':settings.panel_app_dir,'panel_data_dir':settings.panel_data_dir,'node_services':settings.node_services,'nodes':[n.model_dump() for n in settings.nodes],'extra_paths':settings.extra_paths,'backup_dir':settings.backup_dir,'retention_count':settings.retention_count,'schedule_cron':settings.schedule_cron,'telegram_configured':bool(settings.telegram_bot_token and settings.telegram_chat_id),'encryption_configured':bool(settings.encryption_passphrase)}

@app.get('/api/reports')
def reports(request:Request):
    require_auth(request)
    base=Path(settings.backup_dir); items=[]
    if base.exists():
        for p in sorted(base.glob('ITPanel-Backup-*.tar.gz.enc'),key=lambda x:x.stat().st_mtime,reverse=True):
            side=p.with_suffix(p.suffix+'.health.json'); report=json.loads(side.read_text()) if side.exists() else None
            items.append({'name':p.name,'size':p.stat().st_size,'modified':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(),'health':report.get('health') if report else 'UNKNOWN','checks':report.get('checks',[]) if report else []})
    return {'items':items}

@app.get('/api/reports/{name}/download')
def download(name:str,request:Request):
    require_auth(request)
    if '/' in name or '\\' in name or not name.endswith('.tar.gz.enc'): raise HTTPException(400,'Invalid name')
    p=Path(settings.backup_dir)/name
    if not p.is_file(): raise HTTPException(404,'Not found')
    return FileResponse(p,filename=p.name,media_type='application/octet-stream')

@app.post('/api/config')
def update_config(request:Request,payload:dict):
    require_auth(request)
    allowed={'panel_app_dir','panel_data_dir','node_services','nodes','extra_paths','backup_dir','retention_count','schedule_cron','telegram_bot_token','telegram_chat_id','encryption_passphrase','bind_host','bind_port'}
    data=settings.model_dump()
    for k,v in payload.items():
        if k not in allowed: raise HTTPException(400,f'Unsupported setting: {k}')
        if k in {'telegram_bot_token','encryption_passphrase'} and v=='': continue
        data[k]=v
    new=Settings(**data)
    if len(new.encryption_passphrase)<16: raise HTTPException(400,'Encryption passphrase must be at least 16 characters')
    if new.retention_count<1 or new.retention_count>365: raise HTTPException(400,'Retention count must be between 1 and 365')
    for candidate in (Path(new.backup_dir),Path(new.panel_app_dir),Path(new.panel_data_dir)):
        if not candidate.is_absolute() or candidate == Path('/') or '..' in candidate.parts: raise HTTPException(400,'All storage paths must be safe absolute paths')
    backup=Path(new.backup_dir).resolve(); app_path=Path(new.panel_app_dir).resolve(); data_path=Path(new.panel_data_dir).resolve()
    if backup==app_path or backup==data_path or app_path in backup.parents or data_path in backup.parents or backup in app_path.parents or backup in data_path.parents: raise HTTPException(400,'Backup directory must not overlap Panel source or persistent data directories')
    if not (1024<=new.bind_port<=65535): raise HTTPException(400,'Invalid bind port')
    import ipaddress
    try:
        if str(ipaddress.ip_address(new.bind_host))!='127.0.0.1': raise HTTPException(400,'Dashboard must bind to 127.0.0.1; use an HTTPS reverse proxy for remote access')
    except ValueError: raise HTTPException(400,'bind_host must be a loopback IP address')
    if new.schedule_cron and (len(new.schedule_cron)!=5 or new.schedule_cron[2]!=':' or not new.schedule_cron[:2].isdigit() or not new.schedule_cron[3:].isdigit() or int(new.schedule_cron[:2])>23 or int(new.schedule_cron[3:])>59): raise HTTPException(400,'Schedule must be UTC HH:MM or empty')
    new.save(); settings.__dict__.update(new.__dict__)
    return {'saved':True,'restart_required':True}

@app.on_event('startup')
async def scheduler_loop():
    async def loop():
        last_day=None
        while True:
            try:
                # Intentionally supports daily UTC HH:MM only; no ambiguous cron parser.
                spec=settings.schedule_cron.strip()
                if spec and len(spec)==5 and spec[2]==':':
                    now=datetime.now(timezone.utc); key=now.strftime('%Y-%m-%d %H:%M')
                    if now.strftime('%H:%M')==spec and last_day!=key and not STATE['running']:
                        last_day=key; threading.Thread(target=run_job,args=('scheduled-'+secrets.token_hex(4),),daemon=True).start()
            except Exception as e: STATE['last_error']='Scheduler: '+str(e)
            await asyncio.sleep(20)
    asyncio.create_task(loop())
