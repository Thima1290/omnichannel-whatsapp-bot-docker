"""Ficha de cada número de WhatsApp: o que já se sabe de atendimentos anteriores.

Fica num arquivo SQLite no servidor (volume ./dados). Não guarda foto nem dados
do documento, só a data em que ele foi aprovado. Fichas sem contato há
`dias_guardar_ficha` dias são apagadas.
"""
import json
import os
import sqlite3
import threading
import time

from .config import settings

CAMPOS = ("nome", "cpf", "processos", "documento_em", "ultimo_status",
          "ultimo_contato", "repasses")


class Fichas:
    def __init__(self, caminho: str):
        if caminho != ":memory:":
            os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
        self._db = sqlite3.connect(caminho, check_same_thread=False)
        if caminho != ":memory:":
            # Dados pessoais: só o dono (root no servidor) lê.
            try:
                os.chmod(os.path.dirname(caminho) or ".", 0o700)
                os.chmod(caminho, 0o600)
            except OSError:
                pass
        self._trava = threading.Lock()
        self._limpeza = 0.0
        with self._trava, self._db:
            self._db.execute("""CREATE TABLE IF NOT EXISTS fichas (
                numero TEXT PRIMARY KEY, nome TEXT DEFAULT '', cpf TEXT DEFAULT '',
                processos TEXT DEFAULT '[]', documento_em REAL DEFAULT 0,
                ultimo_status TEXT DEFAULT '', ultimo_contato REAL DEFAULT 0,
                repasses INTEGER DEFAULT 0)""")

    def carregar(self, numero: str) -> dict | None:
        with self._trava:
            row = self._db.execute(
                f"SELECT {', '.join(CAMPOS)} FROM fichas WHERE numero = ?", (numero,)).fetchone()
        if not row:
            return None
        ficha = dict(zip(CAMPOS, row))
        ficha["processos"] = json.loads(ficha["processos"] or "[]")
        return ficha

    def salvar(self, numero: str, **campos) -> None:
        campos = {k: v for k, v in campos.items() if k in CAMPOS}
        if "processos" in campos:
            campos["processos"] = json.dumps(campos["processos"][-10:], ensure_ascii=False)
        with self._trava, self._db:
            self._db.execute("INSERT OR IGNORE INTO fichas (numero) VALUES (?)", (numero,))
            if campos:
                sets = ", ".join(f"{k} = ?" for k in campos)
                self._db.execute(f"UPDATE fichas SET {sets} WHERE numero = ?",
                                 (*campos.values(), numero))

    def apagar_antigas(self, dias: int, agora: float | None = None) -> int:
        limite = (agora or time.time()) - dias * 86400
        with self._trava, self._db:
            return self._db.execute("DELETE FROM fichas WHERE ultimo_contato < ?", (limite,)).rowcount

    def limpar_de_vez_em_quando(self) -> None:
        if time.time() - self._limpeza > 86400:
            self._limpeza = time.time()
            self.apagar_antigas(settings.dias_guardar_ficha)


_fichas: Fichas | None = None


def padrao() -> Fichas:
    global _fichas
    if _fichas is None:
        _fichas = Fichas(settings.arquivo_fichas)
    return _fichas
