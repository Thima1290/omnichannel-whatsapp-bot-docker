"""Passo 2: leitura do documento (RG, CNH ou CPF) e comparação de rosto.

- Leitura: modelo com visão do Groq (plano gratuito), via API compatível com OpenAI.
- Rosto: OpenCV (YuNet para detectar, SFace para comparar), roda no servidor, sem custo.
- PDF: a primeira página é convertida em imagem com pypdfium2.
"""
import base64
import difflib
import json
import logging
import re
import unicodedata

import cv2
import httpx
import numpy as np

from . import cpf as cpf_util
from .config import settings

log = logging.getLogger("sgp.documento")

PROMPT = """Você recebe a imagem de um documento brasileiro de identificação.
Responda SOMENTE com um JSON no formato:
{"legivel": true|false, "tipo": "RG"|"CNH"|"CPF"|"OUTRO", "nome": "...", "cpf": "...",
 "numeros": ["...", "..."], "tem_foto": true|false}
Regras:
- copie nome e CPF exatamente como aparecem; use null se não conseguir ler;
- o CPF tem 11 dígitos, no formato 000.000.000-00, e fica no campo marcado "CPF".
  Na CNH, não confunda com o Nº de registro, o número do documento, o RENACH ou o espelho;
- em "numeros", transcreva TODOS os números com 11 dígitos que aparecem no documento
  (com ou sem pontos e traço), mesmo que não tenha certeza de qual é o CPF;
- "legivel" é false se a imagem estiver borrada, cortada ou não for um documento."""


# ---------- imagem ----------

def eh_pdf(arquivo: bytes, mimetype: str) -> bool:
    return "pdf" in (mimetype or "") or arquivo[:4] == b"%PDF"


def para_imagem(arquivo: bytes, mimetype: str) -> np.ndarray | None:
    """Converte foto ou PDF em imagem BGR (OpenCV)."""
    if eh_pdf(arquivo, mimetype):
        import pypdfium2 as pdfium
        pagina = pdfium.PdfDocument(arquivo)[0]
        largura, altura = pagina.get_size()
        # Resolução alta (a CNH-e ocupa só parte da página A4), mas sem estourar a memória.
        escala = min(4.0, 4000 / max(largura, altura, 1))
        rgb = pagina.render(scale=escala).to_numpy()
        return cortar_margens(cv2.cvtColor(rgb[:, :, :3], cv2.COLOR_RGB2BGR))
    img = cv2.imdecode(np.frombuffer(arquivo, np.uint8), cv2.IMREAD_COLOR)
    if img is not None and img.shape[0] * img.shape[1] > 50_000_000:
        return None          # imagem absurda (ex.: "bomba" de pixels): recusa
    return img


def cortar_margens(img: np.ndarray, folga: int = 20) -> np.ndarray:
    """Corta as bordas brancas (página de PDF), para o documento ocupar a imagem."""
    cinza = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    ys, xs = np.nonzero(cinza < 235)
    if len(xs) == 0:
        return img
    h, w = cinza.shape
    x0, x1 = max(0, xs.min() - folga), min(w, xs.max() + folga + 1)
    y0, y1 = max(0, ys.min() - folga), min(h, ys.max() + folga + 1)
    if (x1 - x0) * (y1 - y0) < 0.02 * w * h:     # sobrou quase nada: melhor não cortar
        return img
    return img[y0:y1, x0:x1]


_CPF_NO_TEXTO = re.compile(r"(?<!\d)\d{3}[.\s]?\d{3}[.\s]?\d{3}[-\s]?\d{2}(?!\d)")


def cpfs_no_texto_do_pdf(arquivo: bytes) -> tuple[bool, list[str]]:
    """Lê o texto embutido do PDF (se houver). Devolve (tem_texto, números de 11 dígitos)."""
    import pypdfium2 as pdfium
    try:
        pdf = pdfium.PdfDocument(arquivo)
        texto = " ".join(pdf[i].get_textpage().get_text_bounded() for i in range(min(len(pdf), 3)))
    except Exception:
        log.exception("falha ao ler o texto do PDF")
        return False, []
    numeros = [re.sub(r"\D", "", m) for m in _CPF_NO_TEXTO.findall(texto)]
    return bool(texto.strip()), numeros


def reduzir(img: np.ndarray, lado_max: int = 2000) -> np.ndarray:
    h, w = img.shape[:2]
    escala = lado_max / max(h, w)
    return cv2.resize(img, (int(w * escala), int(h * escala))) if escala < 1 else img


def jpeg_base64(img: np.ndarray) -> str:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return base64.b64encode(buf.tobytes()).decode()


# ---------- leitura com IA ----------

async def ler_documento(img: np.ndarray) -> dict:
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY não configurada")
    corpo = {
        "model": settings.groq_modelo_visao,
        "temperature": 0,
        "max_tokens": settings.groq_max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url",
             "image_url": {"url": "data:image/jpeg;base64," + jpeg_base64(reduzir(img))}},
        ]}],
    }
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post("https://api.groq.com/openai/v1/chat/completions",
                         headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                         json=corpo)
        r.raise_for_status()
    texto = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", texto, re.S)
    return json.loads(m.group(0) if m else texto)


# ---------- comparação de nome ----------

def _normalizar_nome(nome: str) -> list[str]:
    s = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().upper()
    return [p for p in re.findall(r"[A-Z]+", s) if p not in {"DA", "DE", "DO", "DAS", "DOS", "E"}]


def nomes_conferem(informado: str, documento: str) -> bool:
    a, b = _normalizar_nome(informado), _normalizar_nome(documento)
    if len(a) < 2 or len(b) < 2:
        return False
    if a[0] != b[0] or a[-1] != b[-1]:          # primeiro e último nome precisam bater
        return False
    return set(a) <= set(b) or difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio() >= 0.85


# ---------- comparação de rosto ----------

_modelos = {}


def _modelos_rosto():
    if not _modelos:
        _modelos["det"] = cv2.FaceDetectorYN.create(settings.modelo_yunet, "", (320, 320), 0.8)
        _modelos["rec"] = cv2.FaceRecognizerSF.create(settings.modelo_sface, "")
    return _modelos["det"], _modelos["rec"]


def _maior_rosto(img: np.ndarray):
    det, _ = _modelos_rosto()
    h, w = img.shape[:2]
    det.setInputSize((w, h))
    _, rostos = det.detect(img)
    if rostos is None or len(rostos) == 0:
        return None
    return max(rostos, key=lambda f: f[2] * f[3])


def rostos_conferem(img_doc: np.ndarray, img_perfil: np.ndarray) -> bool | None:
    """True/False se achou rosto nas duas imagens; None se não deu para comparar."""
    try:
        _, rec = _modelos_rosto()
        r1, r2 = _maior_rosto(img_doc), _maior_rosto(img_perfil)
        if r1 is None or r2 is None:
            return None
        e1 = rec.feature(rec.alignCrop(img_doc, r1))
        e2 = rec.feature(rec.alignCrop(img_perfil, r2))
        score = rec.match(e1, e2, cv2.FaceRecognizerSF_FR_COSINE)
        log.info("similaridade de rosto: %.3f", score)
        return bool(score >= settings.limite_rosto)
    except cv2.error:
        log.exception("falha na comparação de rosto")
        return None
