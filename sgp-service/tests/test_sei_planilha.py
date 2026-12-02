"""Testes com dados fictícios (nunca coloque dados reais aqui: o repositório é público)."""
import asyncio

import httpx
import pytest

from app import integracoes, planilha, sei as sei_mod
from app.config import settings

PROC = "00000.000001/2026-00"
CPF = "52998224725"

VALORES = [
    ["NÚMERO DO PROCESSO", "NOME", "CPF", "TELEFONE", "TOTAL A RECEBER", "STATUS", "DATA DESPACHO", "DATA ZAP"],
    [PROC, "MARIA FICTICIA", "529.982.247-25", "", "R$ 1.000,00", "✅ OK", "10/11/2026", ""],
    ["00000.000002/2026-00", "JOSE FICTICIO", "111.444.777-35", "", "", "", "", ""],
]


def test_planilha_mapear_e_buscar():
    linhas = planilha.mapear(VALORES)
    assert len(linhas) == 2 and linhas[0]["valor"] == "R$ 1.000,00"
    assert planilha.buscar(linhas, "00000000001202600", CPF)["nome"] == "MARIA FICTICIA"
    assert planilha.buscar(linhas, PROC, "11144477735") is None
    assert planilha.processo_existe(linhas, "00000.000002/2026-00")


def _transport(estado):
    def handler(req: httpx.Request):
        if req.url.path.endswith("/login"):
            estado["logins"] += 1
            return httpx.Response(200, json={"Token": f"t{estado['logins']}"})
        if req.headers.get("token") != f"t{estado['logins']}" or estado.pop("expirar", False):
            return httpx.Response(401)
        if req.url.path.endswith("/procedimentos/documentos"):
            if req.url.params["protocolo_procedimento"] != PROC:
                return httpx.Response(200, json={"Documentos": []})
            return httpx.Response(200, json={"Documentos": [
                {"DocumentoFormatado": "1", "Descricao": "Requerimento",
                 "AndamentoGeracao": {"DataHora": "2026-01-02T09:00:00", "Unidade": {"Sigla": "PROTOCOLO"}}},
                {"DocumentoFormatado": "2", "Descricao": "Despacho",
                 "AndamentoGeracao": {"DataHora": "2026-03-05T10:20:00", "Unidade": {"Sigla": "SGP"}}},
            ]})
        if req.url.path.endswith("/procedimentos/consulta") and estado.get("consulta"):
            if req.url.params["protocolo_procedimento"] != PROC:
                return httpx.Response(422)
            return httpx.Response(200, json={
                "ProcedimentoFormatado": PROC, "TipoProcedimento": {"Nome": "Pessoal: Indenização"},
                "UltimoAndamento": {"Descricao": "Processo remetido pela unidade SGP",
                                    "DataHora": "20/11/2026 15:10:00", "Unidade": {"Sigla": "SGP"}},
                "UnidadesProcedimentoAberto": [{"Unidade": {"Sigla": "SEFAZ-PAG"}}],
                "Interessados": [{"Nome": "JOSE FICTICIO DA SILVA", "Sigla": "111.444.777-35"}]})
        if req.url.path.endswith("/documentos/baixar"):
            texto = "CPF: 529.982.247-25" if req.url.params["protocolo_documento"] == "1" else "despacho"
            return httpx.Response(200, text=texto)
        return httpx.Response(404)
    return httpx.MockTransport(handler)


@pytest.fixture
def sei_falso(monkeypatch):
    monkeypatch.setattr(settings, "sei_usuario", "bot")
    monkeypatch.setattr(settings, "sei_senha", "x")
    monkeypatch.setattr(settings, "sei_id_unidade", "1")
    estado = {"logins": 0}
    cliente = sei_mod.ClienteSEI(transport=_transport(estado))
    monkeypatch.setattr(sei_mod, "sei", cliente)
    return cliente, estado


def test_sei_processo_e_renovacao_token(sei_falso):
    cliente, estado = sei_falso
    proc = asyncio.run(cliente.processo(PROC))
    assert proc.ultimo.tipo == "Despacho" and proc.ultimo.unidade == "SGP"
    estado["expirar"] = True
    assert asyncio.run(cliente.processo(PROC)) is not None
    assert estado["logins"] == 2
    assert asyncio.run(cliente.processo("00000.000009/2026-00")) is None
    assert asyncio.run(cliente.cpf_aparece(proc, CPF))
    assert not asyncio.run(cliente.cpf_aparece(proc, "11144477735"))


def _consultar(monkeypatch, linhas, processo=PROC, cpf=CPF):
    async def falso():
        return planilha.mapear(linhas)
    monkeypatch.setattr(planilha, "linhas", falso)
    return asyncio.run(integracoes.consultar_processo(processo, cpf))


def test_consulta_com_planilha(sei_falso, monkeypatch):
    r = _consultar(monkeypatch, VALORES)
    assert r.cpf_e_interessado
    assert "Despacho em 05/03/2026" in r.resumo and "R$ 1.000,00" in r.resumo
    assert "Encaminhado pela SGP em: 10/11/2026" in r.resumo


def test_consulta_so_sei_acha_cpf_no_documento(sei_falso, monkeypatch):
    r = _consultar(monkeypatch, [])
    assert r.cpf_e_interessado and "ainda não há cálculo" in r.resumo


def test_consulta_cpf_de_outra_pessoa(sei_falso, monkeypatch):
    r = _consultar(monkeypatch, [], cpf="11144477735")
    assert r.encontrado and not r.cpf_e_interessado


def test_processo_inexistente(sei_falso, monkeypatch):
    r = _consultar(monkeypatch, [], processo="00000.000009/2026-00")
    assert not r.encontrado and not r.erro


def test_sei_fora_do_ar(monkeypatch):
    monkeypatch.setattr(settings, "sei_usuario", "")
    r = _consultar(monkeypatch, [])
    assert r.erro


def test_consulta_com_interessados_do_sei(sei_falso, monkeypatch):
    _cliente, estado = sei_falso
    estado["consulta"] = True
    r = _consultar(monkeypatch, [], cpf="11144477735")   # CPF está como sigla do interessado
    assert r.cpf_e_interessado
    assert "Tipo: Pessoal: Indenização" in r.resumo
    assert "Processo remetido pela unidade SGP em 20/11/2026" in r.resumo
    assert "Está atualmente em: SEFAZ-PAG" in r.resumo


def test_interessado_pelo_nome(sei_falso, monkeypatch):
    _cliente, estado = sei_falso
    estado["consulta"] = True

    async def falso():
        return []
    monkeypatch.setattr(planilha, "linhas", falso)
    r = asyncio.run(integracoes.consultar_processo(PROC, "22233344405", "Jose Ficticio Silva"))
    assert r.cpf_e_interessado
