"""Passo 3: consulta à API REST do SEI (mesma API usada no robo-verbas-sei).

Endpoints usados:
- POST /v1/orgaos/usuarios/login                      -> token (vale até a meia-noite)
- GET  /v1/unidades/{id}/procedimentos/documentos     -> documentos do processo
- GET  /v1/unidades/{id}/documentos/baixar            -> conteúdo (HTML) de um documento

O token é guardado em memória e renovado sozinho quando o SEI recusa.
"""
import asyncio
import logging
import re
from dataclasses import dataclass, field

import httpx

from .config import settings

log = logging.getLogger("sgp.sei")


class ErroSEI(Exception):
    pass


@dataclass
class Documento:
    protocolo: str
    tipo: str
    data: str = ""
    unidade: str = ""


@dataclass
class ProcessoSEI:
    numero: str
    documentos: list[Documento] = field(default_factory=list)

    @property
    def ultimo(self) -> Documento | None:
        return self.documentos[-1] if self.documentos else None


def _data(d: dict) -> str:
    gera = d.get("AndamentoGeracao") or {}
    if gera.get("DataHora"):
        return str(gera["DataHora"])
    ass = d.get("Assinaturas") or []
    return str(ass[-1].get("DataHora", "")) if ass else str(d.get("Data", ""))


def _unidade(d: dict) -> str:
    u = (d.get("AndamentoGeracao") or {}).get("Unidade") or d.get("UnidadeGeradora") or {}
    return u.get("Sigla") or u.get("Descricao") or "" if isinstance(u, dict) else str(u)


class ClienteSEI:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._token = ""
        self._lock = asyncio.Lock()
        self._transport = transport

    def _cliente(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=settings.sei_url, timeout=30, transport=self._transport)

    async def _login(self) -> str:
        if not (settings.sei_usuario and settings.sei_senha):
            raise ErroSEI("SEI_USUARIO/SEI_SENHA não configurados")
        async with self._cliente() as c:
            r = await c.post("/v1/orgaos/usuarios/login", json={
                "Usuario": settings.sei_usuario, "Senha": settings.sei_senha,
                "Orgao": settings.sei_orgao})
        if r.status_code != 200:
            raise ErroSEI(f"login recusado ({r.status_code})")
        dados = r.json()
        token = dados.get("Token") or dados.get("token")
        if not token:
            raise ErroSEI("SEI não devolveu token")
        return token

    async def _get(self, caminho: str, params: dict) -> httpx.Response:
        for tentativa in range(2):
            async with self._lock:
                if not self._token:
                    self._token = await self._login()
                token = self._token
            async with self._cliente() as c:
                r = await c.get(caminho, params=params, headers={"token": token})
            if r.status_code in (401, 403) or (r.status_code == 422 and tentativa == 0):
                async with self._lock:
                    if self._token == token:
                        self._token = ""          # força novo login
                continue
            return r
        return r

    async def processo(self, numero: str) -> ProcessoSEI | None:
        """Lista os documentos do processo (do mais antigo ao mais recente)."""
        r = await self._get(f"/v1/unidades/{settings.sei_id_unidade}/procedimentos/documentos", {
            "protocolo_procedimento": numero, "sinal_geracao": "S",
            "sinal_assinaturas": "S", "quantidade": 1000})
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise ErroSEI(f"erro ao consultar processo ({r.status_code})")
        docs = r.json().get("Documentos") or []
        if not docs:
            return None
        return ProcessoSEI(numero, [
            Documento(protocolo=str(d.get("DocumentoFormatado", "")),
                      tipo=str(d.get("Descricao") or (d.get("Serie") or {}).get("Nome", "")),
                      data=_data(d), unidade=_unidade(d))
            for d in docs])

    async def conteudo(self, protocolo_documento: str) -> str:
        r = await self._get(f"/v1/unidades/{settings.sei_id_unidade}/documentos/baixar",
                            {"protocolo_documento": protocolo_documento})
        return r.text if r.status_code == 200 else ""

    async def cpf_aparece(self, proc: ProcessoSEI, cpf: str, ultimos: int = 5) -> bool:
        """Procura o CPF no texto dos documentos mais recentes do processo."""
        n = re.sub(r"\D", "", cpf)
        alvos = {n, f"{n[:3]}.{n[3:6]}.{n[6:9]}-{n[9:]}"}
        for doc in reversed(proc.documentos[-ultimos:]):
            texto = await self.conteudo(doc.protocolo)
            if any(a in texto for a in alvos):
                return True
        return False


sei = ClienteSEI()
