"""Serviço SGP: recebe os webhooks da Evolution API e conduz o atendimento."""
import asyncio
import hmac
import logging
import time
from collections import OrderedDict, defaultdict, deque

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request

from . import evolution
from .agente import AtendimentoIA
from .config import settings
from .conversa import Atendimento
from .mensagem import extrair

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sgp")

app = FastAPI(title="Serviço SGP")
# ---- travas contra respostas em loop ----
# A Evolution pode reenviar o mesmo evento (reconexão, sincronização) e o outro
# lado pode ser um robô com resposta automática. Por isso:
#  - cada id de mensagem só é processado uma vez;
#  - mensagens antigas (sincronização de histórico) são ignoradas;
#  - mensagens do mesmo número são atendidas uma de cada vez;
#  - o bot manda no máximo N mensagens por número em 10 minutos.
_vistos: OrderedDict[str, None] = OrderedDict()
_travas: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_envios: dict[str, deque] = defaultdict(deque)
MAX_IDADE_S = 300
JANELA_ENVIO_S = 600


def ja_visto(id_msg: str) -> bool:
    if not id_msg:
        return False
    if id_msg in _vistos:
        return True
    _vistos[id_msg] = None
    if len(_vistos) > 2000:
        _vistos.popitem(last=False)
    return False


def antiga(m) -> bool:
    ts = (m.raw or {}).get("messageTimestamp")
    try:
        return time.time() - float(ts) > MAX_IDADE_S
    except (TypeError, ValueError):
        return False


async def enviar_limitado(numero: str, texto: str):
    agora = time.time()
    fila = _envios[numero]
    while fila and agora - fila[0] > JANELA_ENVIO_S:
        fila.popleft()
    if len(fila) >= settings.max_respostas_10min:
        log.warning("limite de respostas para ...%s; mensagem não enviada", numero[-4:])
        return
    fila.append(agora)
    await evolution.enviar_texto(numero, texto)


_partes = (enviar_limitado, evolution.baixar_midia, evolution.foto_perfil)
if settings.modo_atendimento == "agente" and settings.groq_api_key:
    atendimento = AtendimentoIA(*_partes)
    log.info("modo de atendimento: agente (IA conversando)")
else:
    atendimento = Atendimento(*_partes)
    log.info("modo de atendimento: roteiro")


async def _processar(m):
    try:
        async with _travas[m.numero]:
            await atendimento.processar(m)
    except Exception:
        log.exception("erro ao processar mensagem de %s", m.numero[-4:])


if not settings.webhook_token:
    log.warning("WEBHOOK_TOKEN vazio: qualquer um que alcance esta porta pode simular mensagens")


def token_ok(recebido: str | None) -> bool:
    if not settings.webhook_token:
        return True
    return hmac.compare_digest((recebido or "").encode(), settings.webhook_token.encode())


@app.post("/webhook/evolution")
async def webhook(request: Request, tarefas: BackgroundTasks):
    if not token_ok(request.query_params.get("token") or request.headers.get("x-webhook-token")):
        raise HTTPException(status_code=401, detail="token inválido")
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="json inválido")
    m = extrair(payload) if isinstance(payload, dict) else None
    if m and not ja_visto(m.id) and not antiga(m):
        # Responde rápido à Evolution e processa em segundo plano.
        tarefas.add_task(_processar, m)
    return {"ok": True}


@app.get("/saude")
async def saude():
    return {"status": "ok"}
