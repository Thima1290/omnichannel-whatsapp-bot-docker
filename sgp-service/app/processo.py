"""Validação do número de processo SEI."""
import re

# Formato usual do SEI: 00000.000000/0000-00 (o número de dígitos varia entre órgãos)
_PADRAO = re.compile(r"^\d{5}\.?\d{6}/?\d{4}-?\d{2}$")


def normalizar(numero: str) -> str:
    return re.sub(r"\s", "", numero or "")


def valido(numero: str) -> bool:
    n = normalizar(numero)
    return bool(_PADRAO.match(n)) or (n.isdigit() and 15 <= len(n) <= 20)
