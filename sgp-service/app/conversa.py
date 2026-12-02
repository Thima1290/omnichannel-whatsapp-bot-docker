"""Fluxo de triagem: nome → CPF → processo → documento → verificação → resultado.

O estado de cada pessoa fica em memória (suficiente para o protótipo; trocar
por Redis antes de produção para não perder conversas ao reiniciar).
"""
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Awaitable, Callable

from . import cpf as cpf_util
from . import integracoes
from . import processo as processo_util
from .config import settings
from .mensagem import Mensagem


class Etapa(str, Enum):
    INICIO = "inicio"
    NOME = "nome"
    CPF = "cpf"
    PROCESSO = "processo"
    DOCUMENTO = "documento"
    ATENDENTE = "atendente"   # já repassado: o bot fica em silêncio
    FIM = "fim"


@dataclass
class Sessao:
    etapa: Etapa = Etapa.INICIO
    nome: str = ""
    cpf: str = ""
    processo: str = ""
    tentativas: int = 0
    repassado_em: float = 0.0
    dados: dict = field(default_factory=dict)


PALAVRAS_ATENDENTE = {"atendente", "humano", "pessoa", "falar com alguem", "falar com alguém"}
PALAVRAS_REINICIO = {"menu", "reiniciar", "recomeçar", "recomecar", "inicio", "início"}

TXT = {
    "boas_vindas": ("Olá! 👋 Sou a *Meg*, assistente virtual da SGP/SEAD-PI.\n"
                    "Vou te ajudar a consultar o andamento do seu processo.\n\n"
                    "Para começar, qual é o seu *nome completo*?\n\n"
                    "_A qualquer momento, digite *atendente* para falar com uma pessoa._"),
    "pede_cpf": "Obrigada, {nome}! Agora me informe o seu *CPF* (só números ou com pontos).",
    "cpf_invalido": "Esse CPF não parece válido. Pode conferir e enviar de novo?",
    "nome_invalido": "Pode me informar o seu *nome completo* (nome e sobrenome)?",
    "pede_processo": "Certo. Qual é o *número do processo SEI* que você quer consultar?",
    "processo_invalido": ("Não reconheci esse número. O processo SEI costuma ter o formato "
                          "*00000.000000/0000-00*. Pode enviar de novo?"),
    "pede_documento": ("Para sua segurança, preciso confirmar sua identidade. 🔒\n"
                       "Envie uma *foto ou PDF* de um documento com foto: *RG, CNH ou CPF*."),
    "documento_formato": "Preciso de uma *foto* ou *PDF* do documento. Pode enviar novamente?",
    "verificando": "Recebi! Estou conferindo o documento, só um instante... ⏳",
    "doc_reprovado": ("Não consegui confirmar seus dados pelo documento enviado "
                      "({motivo}). Pode enviar uma foto mais nítida, de frente e sem reflexo?"),
    "consultando": "Identidade confirmada ✅ Consultando o processo...",
    "nao_interessado": ("Por segurança, só posso informar o andamento para pessoas "
                        "interessadas no processo. Vou passar seu atendimento para a equipe."),
    "sistema_fora": ("Não consegui acessar o sistema agora. Vou passar seu atendimento "
                     "para a equipe, que vai te responder por aqui."),
    "nao_encontrado": "Não encontrei esse processo. Vou passar seu atendimento para a equipe.",
    "final": "\n\nSe precisar de mais alguma coisa, digite *menu* para recomeçar ou *atendente*.",
    "repassado": ("Certo! Encaminhei seu atendimento para a equipe da SGP. "
                  "Em breve alguém vai te responder por aqui. 🙋"),
}


Enviar = Callable[[str, str], Awaitable[None]]


class Atendimento:
    def __init__(self, enviar: Enviar, baixar_midia, foto_perfil,
                 servicos=integracoes):
        self.sessoes: dict[str, Sessao] = {}
        self.enviar = enviar
        self.baixar_midia = baixar_midia
        self.foto_perfil = foto_perfil
        self.servicos = servicos

    async def _repassar(self, s: Sessao, numero: str, motivo: str, aviso: str | None = None):
        await self.enviar(numero, aviso or TXT["repassado"])
        await self.servicos.repassar_atendente(numero, motivo, {
            "nome": s.nome, "cpf": cpf_util.mascarar(s.cpf), "processo": s.processo,
            "etapa": s.etapa.value, **s.dados})
        s.etapa = Etapa.ATENDENTE
        s.repassado_em = time.time()

    async def _falhou(self, s: Sessao, numero: str, texto: str, motivo: str):
        s.tentativas += 1
        if s.tentativas >= settings.max_tentativas:
            await self._repassar(s, numero, motivo)
        else:
            await self.enviar(numero, texto)

    async def processar(self, m: Mensagem) -> None:
        s = self.sessoes.setdefault(m.numero, Sessao())
        texto_min = m.texto.lower().strip()

        if texto_min in PALAVRAS_REINICIO:
            s = self.sessoes[m.numero] = Sessao()
        if s.etapa == Etapa.ATENDENTE:
            if time.time() - s.repassado_em < settings.horas_silencio_apos_repasse * 3600:
                return
            s = self.sessoes[m.numero] = Sessao()   # passou o prazo: bot volta a atender
        if texto_min in PALAVRAS_ATENDENTE:
            await self._repassar(s, m.numero, "pedido da pessoa")
            return

        if s.etapa in (Etapa.INICIO, Etapa.FIM):
            s.etapa = Etapa.NOME
            await self.enviar(m.numero, TXT["boas_vindas"])

        elif s.etapa == Etapa.NOME:
            if len(m.texto.split()) < 2 or any(ch.isdigit() for ch in m.texto):
                await self._falhou(s, m.numero, TXT["nome_invalido"], "nome inválido")
                return
            s.nome, s.tentativas, s.etapa = m.texto.title(), 0, Etapa.CPF
            await self.enviar(m.numero, TXT["pede_cpf"].format(nome=s.nome.split()[0]))

        elif s.etapa == Etapa.CPF:
            if not cpf_util.valido(m.texto):
                await self._falhou(s, m.numero, TXT["cpf_invalido"], "CPF inválido")
                return
            s.cpf, s.tentativas, s.etapa = cpf_util.limpar(m.texto), 0, Etapa.PROCESSO
            await self.enviar(m.numero, TXT["pede_processo"])

        elif s.etapa == Etapa.PROCESSO:
            if not processo_util.valido(m.texto):
                await self._falhou(s, m.numero, TXT["processo_invalido"], "processo inválido")
                return
            s.processo, s.tentativas, s.etapa = processo_util.normalizar(m.texto), 0, Etapa.DOCUMENTO
            await self.enviar(m.numero, TXT["pede_documento"])

        elif s.etapa == Etapa.DOCUMENTO:
            await self._etapa_documento(s, m)

    async def _etapa_documento(self, s: Sessao, m: Mensagem) -> None:
        if m.tipo_midia not in ("imagem", "pdf"):
            await self._falhou(s, m.numero, TXT["documento_formato"], "documento não enviado")
            return

        await self.enviar(m.numero, TXT["verificando"])
        arquivo, mimetype = await self.baixar_midia(m.id)
        perfil = await self.foto_perfil(m.numero)
        doc = await self.servicos.verificar_documento(
            arquivo, mimetype or m.mimetype or "", s.nome, s.cpf, perfil)
        s.dados["documento"] = {"tipo": doc.tipo, "nome_confere": doc.nome_confere,
                                "cpf_confere": doc.cpf_confere,
                                "rosto_perfil_confere": doc.rosto_perfil_confere}
        if not doc.aprovado:
            motivo = "; ".join(doc.observacoes) or "dados não conferem"
            await self._falhou(s, m.numero, TXT["doc_reprovado"].format(motivo=motivo),
                               f"documento reprovado: {motivo}")
            return

        await self.enviar(m.numero, TXT["consultando"])
        proc = await self.servicos.consultar_processo(s.processo, s.cpf, s.nome)
        if proc.erro:
            await self._repassar(s, m.numero, "falha ao consultar SEI", TXT["sistema_fora"])
            return
        if not proc.encontrado:
            await self._repassar(s, m.numero, "processo não encontrado", TXT["nao_encontrado"])
            return
        if not proc.cpf_e_interessado:
            await self._repassar(s, m.numero, "CPF não é interessado", TXT["nao_interessado"])
            return

        await self.enviar(m.numero, proc.resumo + TXT["final"])
        s.etapa = Etapa.FIM
