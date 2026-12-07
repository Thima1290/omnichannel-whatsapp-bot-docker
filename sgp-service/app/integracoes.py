"""Interfaces das partes que serão implementadas nos próximos passos.

Cada função aqui é um ponto de encaixe. As que ainda não foram implementadas
devolvem respostas de demonstração para que o fluxo completo possa ser
testado no WhatsApp de ponta a ponta.

- Passo 2: `verificar_documento`  (feito: leitura com IA do Groq + comparação de rosto)
- Passo 3: `consultar_processo`   (feito: API do SEI + planilha do Google Sheets)
- Passo 4: `repassar_atendente`   (feito: nota privada + etiqueta no Chatwoot)
"""
import logging
from dataclasses import dataclass, field

log = logging.getLogger("sgp.integracoes")


@dataclass
class ResultadoDocumento:
    legivel: bool
    nome: str | None = None
    cpf: str | None = None
    tipo: str | None = None             # RG, CNH, CPF
    nome_confere: bool = False
    cpf_confere: bool = False
    rosto_perfil_confere: bool | None = None   # None = sem foto de perfil para comparar
    numeros_lidos: int = 0              # quantos números de 11 dígitos a IA transcreveu
    pdf_tem_texto: bool | None = None   # None = não é PDF
    cpf_no_texto_do_pdf: bool = False   # CPF informado achado no texto embutido do PDF
    menor_diferenca: int | None = None  # dígitos diferentes entre o CPF e o número lido mais parecido
    observacoes: list[str] = field(default_factory=list)

    @property
    def aprovado(self) -> bool:
        # A foto de perfil é só um indicador extra: não reprova sozinha.
        return self.legivel and self.nome_confere and self.cpf_confere


@dataclass
class ResultadoProcesso:
    encontrado: bool
    cpf_e_interessado: bool = False
    resumo: str = ""
    erro: bool = False          # SEI fora do ar, login recusado etc.


async def verificar_documento(arquivo: bytes, mimetype: str, nome: str, cpf: str,
                              foto_perfil: bytes | None) -> ResultadoDocumento:
    r = await _verificar_documento(arquivo, mimetype, nome, cpf, foto_perfil)
    # Só o resultado da conferência vai para o log: nunca o nome ou o CPF.
    digitos_cpf = sum(ch.isdigit() for ch in (r.cpf or ""))
    log.info("documento: legivel=%s tipo=%s nome_confere=%s cpf_confere=%s "
             "cpf_lido_digitos=%d numeros_lidos=%d pdf_tem_texto=%s cpf_no_texto_do_pdf=%s "
             "menor_diferenca=%s aprovado=%s motivo=%s",
             r.legivel, r.tipo, r.nome_confere, r.cpf_confere, digitos_cpf, r.numeros_lidos,
             r.pdf_tem_texto, r.cpf_no_texto_do_pdf, r.menor_diferenca,
             r.aprovado, "; ".join(r.observacoes) or "-")
    return r


async def _verificar_documento(arquivo: bytes, mimetype: str, nome: str, cpf: str,
                               foto_perfil: bytes | None) -> ResultadoDocumento:
    from . import cpf as cpf_util
    from . import documento

    img = documento.para_imagem(arquivo, mimetype)
    if img is None:
        return ResultadoDocumento(legivel=False, observacoes=["arquivo não é uma imagem válida"])
    try:
        lido = await documento.ler_documento(img)
    except Exception:
        log.exception("falha ao ler documento com IA")
        return ResultadoDocumento(legivel=False, observacoes=["não consegui ler o documento"])

    cpf_lido = lido.get("cpf")
    r = ResultadoDocumento(legivel=bool(lido.get("legivel")), nome=lido.get("nome"),
                           cpf=str(cpf_lido) if cpf_lido else None, tipo=lido.get("tipo"))
    if not r.legivel:
        r.observacoes.append("documento ilegível")
        return r
    r.nome_confere = documento.nomes_conferem(nome, r.nome or "")
    # A IA só transcreve; quem decide se o CPF informado está no documento é o código.
    numeros = lido.get("numeros")
    numeros = [str(n) for n in numeros if n] if isinstance(numeros, list) else []
    r.numeros_lidos = len(numeros)
    informado = cpf_util.limpar(cpf)
    candidatos = {cpf_util.limpar(str(n)) for n in [r.cpf or "", *numeros]}
    if documento.eh_pdf(arquivo, mimetype):
        # PDF com texto embutido (ex.: CNH-e): o CPF é conferido direto no texto, sem a IA.
        r.pdf_tem_texto, do_texto = documento.cpfs_no_texto_do_pdf(arquivo)
        r.cpf_no_texto_do_pdf = informado in do_texto
        candidatos.update(do_texto)
    r.cpf_confere = len(informado) == 11 and informado in candidatos
    onze = [c for c in candidatos if len(c) == 11]
    if onze and len(informado) == 11:
        r.menor_diferenca = min(sum(a != b for a, b in zip(c, informado)) for c in onze)
    if not r.nome_confere:
        r.observacoes.append("o nome não confere")
    if not r.cpf_confere:
        achou = r.cpf or any(len(c) == 11 for c in candidatos)
        r.observacoes.append("o CPF não confere" if achou else "não achei o CPF no documento")

    if foto_perfil:
        perfil = documento.para_imagem(foto_perfil, "image/jpeg")
        if perfil is not None:
            r.rosto_perfil_confere = documento.rostos_conferem(img, perfil)
    return r


def interessado_confere(consulta, cpf: str, nome: str) -> bool:
    """O SEI costuma guardar o CPF do interessado na sigla; senão, compara o nome."""
    import re
    from .documento import nomes_conferem
    c = re.sub(r"\D", "", cpf)
    for i in (consulta.interessados if consulta else []):
        if re.sub(r"\D", "", i.get("sigla", "")) == c:
            return True
        if nome and nomes_conferem(nome, i.get("nome", "")):
            return True
    return False


def _formatar_data(valor: str) -> str:
    """2026-03-05T10:20:00 -> 05/03/2026; mantém outros formatos como vieram."""
    import re
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", valor or "")
    return f"{m[3]}/{m[2]}/{m[1]}" if m else (valor or "").split(" ")[0]


def montar_resumo(numero: str, proc, linha: dict | None, consulta=None) -> str:
    partes = [f"📄 *Processo {numero}*"]
    if consulta and consulta.tipo:
        partes.append(f"• Tipo: {consulta.tipo}")
    if consulta and consulta.ultimo_andamento:
        partes.append(f"• Último andamento: {consulta.ultimo_andamento}"
                      + (f" em {_formatar_data(consulta.data_ultimo_andamento)}"
                         if consulta.data_ultimo_andamento else ""))
        if consulta.unidades_abertas:
            partes.append(f"• Está atualmente em: {', '.join(consulta.unidades_abertas)}")
        elif consulta.unidade_ultimo_andamento:
            partes.append(f"• Unidade: {consulta.unidade_ultimo_andamento}")
    elif proc and proc.ultimo:
        u = proc.ultimo
        partes.append(f"• Último andamento: {u.tipo or 'documento'}"
                      + (f" em {_formatar_data(u.data)}" if u.data else ""))
        if u.unidade:
            partes.append(f"• Unidade: {u.unidade}")
    if proc and proc.documentos:
        partes.append(f"• Documentos no processo: {len(proc.documentos)}")
    if linha:
        if linha.get("valor"):
            partes.append(f"• Valor calculado: {linha['valor']}")
        # DATA DESPACHO = quando o processo foi despachado para outra diretoria/órgão.
        # DATA ZAP = quando a pessoa entrou em contato pelo WhatsApp (uso interno).
        if linha.get("data_despacho"):
            partes.append(f"• Encaminhado pela SGP em: {linha['data_despacho']}")
        elif linha.get("valor"):
            partes.append("• Situação: cálculo feito, ainda não encaminhado pela SGP")
    else:
        partes.append("• Pagamento: ainda não há cálculo registrado para este processo")
    return "\n".join(partes)


async def consultar_processo(numero_processo: str, cpf: str, nome: str = "") -> ResultadoProcesso:
    from . import planilha
    from .sei import ErroSEI, sei

    try:
        linhas = await planilha.linhas()
    except Exception:
        log.exception("falha ao ler a planilha")
        linhas = []
    linha = planilha.buscar(linhas, numero_processo, cpf)

    consulta, proc, falhou = None, None, False
    try:
        consulta = await sei.consultar(numero_processo)
    except Exception:
        log.exception("falha na consulta do processo no SEI")
        falhou = True
    try:
        proc = await sei.processo(numero_processo)
    except Exception:
        log.exception("falha ao listar documentos no SEI")
        falhou = True

    if falhou and not (consulta or proc or linha):
        return ResultadoProcesso(encontrado=False, erro=True)
    if not (consulta or proc) and not planilha.processo_existe(linhas, numero_processo):
        return ResultadoProcesso(encontrado=False)

    interessado = linha is not None or interessado_confere(consulta, cpf, nome)
    if not interessado and proc:
        try:
            interessado = await sei.cpf_aparece(proc, cpf)
        except Exception:
            log.exception("falha ao procurar CPF nos documentos")
    if not interessado:
        return ResultadoProcesso(encontrado=True, cpf_e_interessado=False)

    return ResultadoProcesso(encontrado=True, cpf_e_interessado=True,
                             resumo=montar_resumo(numero_processo, proc, linha, consulta))


async def repassar_atendente(numero: str, motivo: str, contexto: dict) -> None:
    from .chatwoot import chatwoot
    log.info("repasse para atendente: %s", motivo)
    try:
        await chatwoot.repassar(numero, motivo, contexto)
    except Exception:
        log.exception("falha ao repassar no Chatwoot")

