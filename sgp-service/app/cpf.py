"""Validação e formatação de CPF."""
import re


def limpar(cpf: str) -> str:
    return re.sub(r"\D", "", cpf or "")


def valido(cpf: str) -> bool:
    numeros = limpar(cpf)
    if len(numeros) != 11 or numeros == numeros[0] * 11:
        return False
    for tamanho in (9, 10):
        soma = sum(int(numeros[i]) * (tamanho + 1 - i) for i in range(tamanho))
        digito = (soma * 10) % 11 % 10
        if digito != int(numeros[tamanho]):
            return False
    return True


def formatar(cpf: str) -> str:
    n = limpar(cpf)
    return f"{n[:3]}.{n[3:6]}.{n[6:9]}-{n[9:]}" if len(n) == 11 else cpf


def mascarar(cpf: str) -> str:
    """Mostra só parte do CPF, para logs e mensagens (LGPD)."""
    n = limpar(cpf)
    return f"***.{n[3:6]}.***-{n[9:]}" if len(n) == 11 else "***"
