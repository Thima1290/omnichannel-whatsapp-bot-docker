"""Passo 3: leitura da planilha auxiliar no Google Sheets (somente leitura).

Usa uma conta de serviço do Google (mesmo método do robo-verbas-sei). A planilha
é lida inteira e guardada em memória por alguns minutos para não estourar a cota.
Os nomes das colunas são procurados sem acento e sem diferença de maiúsculas.
"""
import asyncio
import re
import time
import unicodedata

from .config import settings

COLUNAS = {
    "processo": ["NUMERO DO PROCESSO", "PROCESSO"],
    "nome": ["NOME"],
    "cpf": ["CPF"],
    "valor": ["TOTAL A RECEBER"],
    "status": ["STATUS"],
    "data_despacho": ["DATA DESPACHO"],
    "data_zap": ["DATA ZAP"],
}

_cache: dict = {"quando": 0.0, "linhas": []}


def _chave(t: str) -> str:
    return unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().upper().strip()


def _digitos(t: str) -> str:
    return re.sub(r"\D", "", str(t or ""))


def mapear(valores: list[list[str]]) -> list[dict]:
    """Transforma as linhas da planilha em dicionários com nomes padronizados."""
    if not valores:
        return []
    cab = [_chave(c) for c in valores[0]]
    idx = {}
    for campo, nomes in COLUNAS.items():
        for nome in nomes:
            if nome in cab:
                idx[campo] = cab.index(nome)
                break
    linhas = []
    for row in valores[1:]:
        item = {c: (row[i].strip() if i < len(row) else "") for c, i in idx.items()}
        if item.get("processo"):
            linhas.append(item)
    return linhas


def buscar(linhas: list[dict], processo: str, cpf: str) -> dict | None:
    """Linha mais recente da planilha com o mesmo processo e o mesmo CPF."""
    p, c = _digitos(processo), _digitos(cpf)
    achadas = [l for l in linhas if _digitos(l.get("processo")) == p and _digitos(l.get("cpf")) == c]
    return achadas[-1] if achadas else None


def processos_do_cpf(linhas: list[dict], cpf: str) -> list[str]:
    """Números de processo (sem repetir, mais recentes primeiro) ligados a um CPF."""
    c = _digitos(cpf)
    vistos = []
    for l in reversed(linhas):
        if _digitos(l.get("cpf")) == c and l.get("processo") and l["processo"] not in vistos:
            vistos.append(l["processo"])
    return vistos


def processo_existe(linhas: list[dict], processo: str) -> bool:
    p = _digitos(processo)
    return any(_digitos(l.get("processo")) == p for l in linhas)


def _ler_google() -> list[list[str]]:
    import gspread
    gc = gspread.service_account(filename=settings.google_credenciais)
    sh = gc.open_by_key(settings.sheets_id)
    ws = sh.worksheet(settings.sheets_aba) if settings.sheets_aba else sh.get_worksheet(0)
    return ws.get_all_values()


async def linhas() -> list[dict]:
    if not settings.sheets_id:
        return []
    if time.time() - _cache["quando"] > settings.sheets_cache_segundos:
        valores = await asyncio.to_thread(_ler_google)
        _cache.update(quando=time.time(), linhas=mapear(valores))
    return _cache["linhas"]
