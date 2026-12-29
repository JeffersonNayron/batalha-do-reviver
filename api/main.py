from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from api.database import Base, engine, SessionLocal
from api.seed import seed
from api.accounts import seed_admin
from api.routes import router
from api.config import ROOT, get_settings
import api.models  # registers model metadata

@asynccontextmanager
async def lifespan(app: FastAPI):
    with engine.begin() as connection:
        if connection.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(827641907)'))
        elif connection.dialect.name == 'sqlite':
            connection.exec_driver_sql('BEGIN IMMEDIATE')
        Base.metadata.create_all(connection)
        with SessionLocal(bind=connection) as db:
            seed(db)
            seed_admin(db)
    yield

app = FastAPI(title='Batalha do Reviver — API',version='1.0.0',lifespan=lifespan, docs_url='/api/docs', redoc_url=None)
if get_settings().allowed_origin:
    app.add_middleware(CORSMiddleware,allow_origins=[get_settings().allowed_origin], allow_credentials=True, allow_methods=['GET','POST','PUT'],allow_headers=['Content-Type'])
@app.middleware('http')
async def security_headers(request: Request, call_next):
    settings = get_settings()
    if request.method in ('POST','PUT','PATCH','DELETE'):
        origin = request.headers.get('origin', '')
        allowed = {str(request.base_url).rstrip('/'), settings.public_base_url,
                   settings.allowed_origin}
        if origin and origin not in allowed:
            return JSONResponse({'detail': 'Origem não autorizada'}, status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    is_admin = request.url.path == '/admin' or request.url.path.startswith(('/api/v1/auth/', '/api/v1/admin/'))
    response.headers['Referrer-Policy'] = 'no-referrer' if is_admin else 'strict-origin-when-cross-origin'
    if is_admin:
        response.headers['Cache-Control'] = 'no-store'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    return response

app.include_router(router)
web = ROOT/'web'
app.mount('/assets', StaticFiles(directory=str(web/'assets')), name='assets')

@app.get('/favicon.ico',include_in_schema=False)
def favicon():return FileResponse(web/'favicon.svg')

@app.get('/{path:path}',include_in_schema=False)
def spa(path: str):
    if path.startswith('api/'):
        from fastapi import HTTPException
        raise HTTPException(404,'Rota não encontrada')
    if path in ('styles.css','app.js','api-client.js','ui.js','admin.js','favicon.svg'):
        return FileResponse(web/path)
    return FileResponse(web/'index.html')

# Bloqueio temporário do portal durante os testes. Não há exceção para admins.
from fastapi.responses import HTMLResponse

def closed_portal():
    closed = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    headers = {'Cache-Control':'no-store', 'X-Robots-Tag':'noindex, nofollow, noarchive',
               'X-Frame-Options':'DENY', 'X-Content-Type-Options':'nosniff',
               'Content-Security-Policy':"default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}

    @closed.middleware('http')
    async def lock(request: Request, call_next):
        path = request.url.path
        if request.method in ('GET','HEAD'):
            if path == '/api/v1/health':
                return JSONResponse({'status':'ok'},headers=headers)
            if path in ('/assets/reviver-v3.svg','/favicon.ico'):
                return FileResponse(web/'assets'/'reviver-v3.svg',media_type='image/svg+xml',headers=headers)
            if not path.startswith(('/api','/assets/')) and '.' not in path.rsplit('/',1)[-1]:
                page = web/'testes.html'
                if page.is_file():
                    return FileResponse(page,media_type='text/html',headers=headers)
                return HTMLResponse('<html lang="pt-BR"><meta charset="utf-8"><body style="background:#09080a;color:white;text-align:center;padding:10vh 0;font-family:sans-serif"><img src="/assets/reviver-v3.svg" width="190" alt="Batalha do Reviver"><h1>Sistema em fase de testes</h1></body></html>',headers=headers)
        return JSONResponse({'detail':'Sistema em fase de testes'},status_code=503,headers=headers)
    return closed

app = closed_portal()
