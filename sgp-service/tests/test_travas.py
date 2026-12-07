import asyncio
import time

from app import main
from app.mensagem import Mensagem


def test_id_repetido_e_ignorado():
    assert main.ja_visto("abc-1") is False
    assert main.ja_visto("abc-1") is True


def test_mensagem_antiga_e_ignorada():
    velha = Mensagem(numero="5586900000001", id="v", nome_perfil="",
                     raw={"messageTimestamp": int(time.time()) - 3600})
    nova = Mensagem(numero="5586900000001", id="n", nome_perfil="",
                    raw={"messageTimestamp": int(time.time())})
    assert main.antiga(velha) and not main.antiga(nova)


def test_limite_de_respostas_por_numero(monkeypatch):
    enviados = []

    async def falso(n, t):
        enviados.append(t)

    monkeypatch.setattr(main.evolution, "enviar_texto", falso)
    async def go():
        for i in range(main.settings.max_respostas_10min + 5):
            await main.enviar_limitado("5586900000002", f"m{i}")
    asyncio.run(go())
    assert len(enviados) == main.settings.max_respostas_10min
