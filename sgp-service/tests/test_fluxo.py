import asyncio

from app import cpf, integracoes, processo
from app.conversa import Atendimento, Etapa
from app.mensagem import Mensagem, extrair

CPF_OK = "529.982.247-25"
NUM = "5586999990000"


def test_cpf():
    assert cpf.valido(CPF_OK)
    assert cpf.valido("52998224725")
    assert not cpf.valido("529.982.247-24")
    assert not cpf.valido("111.111.111-11")
    assert cpf.mascarar(CPF_OK) == "***.982.***-25"


def test_processo():
    assert processo.valido("00002.000123/2024-11")
    assert processo.valido("00002000123202411")
    assert not processo.valido("123")


def test_extrair_texto_e_imagem():
    base = {"event": "messages.upsert", "data": {
        "key": {"remoteJid": f"{NUM}@s.whatsapp.net", "fromMe": False, "id": "A1"},
        "pushName": "Fulano"}}
    base["data"]["message"] = {"conversation": " oi "}
    assert extrair(base).texto == "oi"
    base["data"]["message"] = {"imageMessage": {"mimetype": "image/jpeg"}}
    assert extrair(base).tipo_midia == "imagem"
    base["data"]["key"]["remoteJid"] = "123@g.us"
    assert extrair(base) is None


class Falso:
    """Substitui as integrações nos testes."""
    def __init__(self, doc_ok=True, interessado=True):
        self.doc_ok, self.interessado, self.repasses = doc_ok, interessado, []
        self.ResultadoDocumento = integracoes.ResultadoDocumento

    async def verificar_documento(self, *a):
        return integracoes.ResultadoDocumento(legivel=True, nome_confere=self.doc_ok,
                                              cpf_confere=True, observacoes=["nome diferente"])

    async def consultar_processo(self, numero, c, nome=""):
        return integracoes.ResultadoProcesso(True, self.interessado, f"Resumo {numero}")

    async def repassar_atendente(self, numero, motivo, ctx):
        self.repasses.append((motivo, ctx))


def rodar(servicos, mensagens):
    enviadas = []

    async def enviar(n, t):
        enviadas.append(t)

    async def baixar(_id):
        return b"img", "image/jpeg"

    async def perfil(_n):
        return None

    a = Atendimento(enviar, baixar, perfil, servicos)

    async def go():
        for m in mensagens:
            await a.processar(m)
    asyncio.run(go())
    return a.sessoes[NUM], enviadas


def txt(t):
    return Mensagem(numero=NUM, id="x", nome_perfil="", texto=t)


DOC = Mensagem(numero=NUM, id="d", nome_perfil="", tipo_midia="imagem")


def test_fluxo_completo():
    s, env = rodar(Falso(), [txt("oi"), txt("maria da silva"), txt(CPF_OK),
                             txt("00002.000123/2024-11"), DOC])
    assert s.etapa == Etapa.FIM
    assert "Resumo 00002.000123/2024-11" in env[-1]
    assert s.nome == "Maria Da Silva"


def test_documento_reprovado_tres_vezes_repassa():
    f = Falso(doc_ok=False)
    s, env = rodar(f, [txt("oi"), txt("maria da silva"), txt(CPF_OK),
                       txt("00002.000123/2024-11"), DOC, DOC, DOC])
    assert s.etapa == Etapa.ATENDENTE
    assert f.repasses[0][0].startswith("documento reprovado")
    assert "529" not in str(f.repasses[0][1])  # CPF vai mascarado


def test_nao_interessado_repassa():
    f = Falso(interessado=False)
    s, _ = rodar(f, [txt("oi"), txt("maria da silva"), txt(CPF_OK),
                     txt("00002.000123/2024-11"), DOC])
    assert s.etapa == Etapa.ATENDENTE and f.repasses[0][0] == "CPF não é interessado"


def test_pedir_atendente_e_menu():
    f = Falso()
    s, _ = rodar(f, [txt("oi"), txt("atendente"), txt("qualquer coisa")])
    assert s.etapa == Etapa.ATENDENTE and len(f.repasses) == 1


def test_sei_fora_repassa():
    f = Falso()

    async def erro(numero, c, nome=""):
        return integracoes.ResultadoProcesso(False, erro=True)
    f.consultar_processo = erro
    s, env = rodar(f, [txt("oi"), txt("maria da silva"), txt(CPF_OK),
                       txt("00002.000123/2024-11"), DOC])
    assert s.etapa == Etapa.ATENDENTE and f.repasses[0][0] == "falha ao consultar SEI"
