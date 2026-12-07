import asyncio
import io
import os

import cv2
import numpy as np
import pytest
from PIL import Image

from app import documento, integracoes
from app.config import settings

CPF = "52998224725"


def _jpeg(cor=(200, 200, 200)) -> bytes:
    img = np.full((300, 500, 3), cor, np.uint8)
    return cv2.imencode(".jpg", img)[1].tobytes()


def _pdf() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (400, 250), "white").save(buf, "PDF")
    return buf.getvalue()


def test_nomes():
    assert documento.nomes_conferem("Maria da Silva", "MARIA APARECIDA DA SILVA")
    assert documento.nomes_conferem("joao souza", "JOÃO SOUZA")
    assert documento.nomes_conferem("Maria Aparecida Silva", "MARIA APARECIDA DA SILVA")
    assert not documento.nomes_conferem("Maria Silva", "JOSE SILVA")
    assert not documento.nomes_conferem("Maria", "MARIA SILVA")


def test_imagem_e_pdf():
    assert documento.para_imagem(_jpeg(), "image/jpeg").shape == (300, 500, 3)
    assert documento.para_imagem(_pdf(), "application/pdf").shape[2] == 3
    assert documento.para_imagem(b"lixo", "image/jpeg") is None


def _verificar(monkeypatch, lido, nome="Maria da Silva", cpf=CPF):
    async def falso(_img):
        return lido
    monkeypatch.setattr(documento, "ler_documento", falso)
    return asyncio.run(integracoes.verificar_documento(_jpeg(), "image/jpeg", nome, cpf, None))


def test_documento_confere(monkeypatch):
    r = _verificar(monkeypatch, {"legivel": True, "tipo": "CNH",
                                 "nome": "MARIA DA SILVA", "cpf": "529.982.247-25"})
    assert r.aprovado and r.rosto_perfil_confere is None


def test_cpf_diferente(monkeypatch):
    r = _verificar(monkeypatch, {"legivel": True, "nome": "MARIA DA SILVA", "cpf": "111.444.777-35"})
    assert not r.aprovado and "o CPF não confere" in r.observacoes


def test_cpf_achado_na_lista_de_numeros(monkeypatch):
    # A IA não soube qual era o CPF, mas transcreveu os números da CNH.
    r = _verificar(monkeypatch, {"legivel": True, "tipo": "CNH", "nome": "MARIA DA SILVA",
                                 "cpf": None, "numeros": ["01234567890", "529.982.247-25"]})
    assert r.aprovado and r.numeros_lidos == 2


def test_numeros_sem_o_cpf_informado(monkeypatch):
    r = _verificar(monkeypatch, {"legivel": True, "tipo": "CNH", "nome": "MARIA DA SILVA",
                                 "cpf": None, "numeros": ["01234567890"]})
    assert not r.aprovado and r.observacoes == ["o CPF não confere"]


def test_sem_cpf_nem_numeros(monkeypatch):
    r = _verificar(monkeypatch, {"legivel": True, "tipo": "CNH", "nome": "MARIA DA SILVA",
                                 "cpf": None, "numeros": None})
    assert not r.aprovado and r.observacoes == ["não achei o CPF no documento"]


def test_cpf_como_numero_e_nome_errado(monkeypatch):
    # Mesmo com o CPF na lista, o nome precisa bater.
    r = _verificar(monkeypatch, {"legivel": True, "nome": "JOSE SOUZA",
                                 "cpf": 52998224725, "numeros": [52998224725]})
    assert r.cpf_confere and not r.aprovado and r.observacoes == ["o nome não confere"]


def test_log_mostra_motivo_sem_dados_pessoais(monkeypatch, caplog):
    caplog.set_level("INFO", logger="sgp.integracoes")
    _verificar(monkeypatch, {"legivel": True, "tipo": "CNH",
                             "nome": "MARIA DA SILVA", "cpf": "111.444.777-35"})
    texto = caplog.text
    assert "cpf_confere=False" in texto and "o CPF não confere" in texto
    assert "cpf_lido_digitos=11" in texto
    for dado in ("MARIA", "Maria", "111.444.777-35", "11144477735", CPF):
        assert dado not in texto


def test_ilegivel(monkeypatch):
    r = _verificar(monkeypatch, {"legivel": False})
    assert not r.aprovado and r.observacoes == ["documento ilegível"]


def test_falha_da_ia_nao_derruba(monkeypatch):
    async def erro(_img):
        raise RuntimeError("sem chave")
    monkeypatch.setattr(documento, "ler_documento", erro)
    r = asyncio.run(integracoes.verificar_documento(_jpeg(), "image/jpeg", "Maria Silva", CPF, None))
    assert not r.aprovado and r.observacoes == ["não consegui ler o documento"]


@pytest.mark.skipif(not os.path.exists(settings.modelo_yunet), reason="modelos de rosto ausentes")
def test_sem_rosto_retorna_none():
    img = documento.para_imagem(_jpeg(), "image/jpeg")
    assert documento.rostos_conferem(img, img) is None
