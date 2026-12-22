#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Identificação PDF/A (ISO 19005) dos arquivos finais.

O Ghostscript converte o conteúdo (fontes embutidas, cores, recursos proibidos), mas a marca
PDF/A fica no catálogo do documento e se perde quando ele é dividido ou remontado. Por isso a
marca e o perfil de cor são gravados aqui, por último, em cada arquivo que será entregue.
Licença: GNU GPLv3
"""

import struct
from pathlib import Path

import pikepdf

VERSOES_PDFA = (1, 2)
NIVEL_CONFORMIDADE = "B"
CHAVE_PARTE = "pdfaid:part"
CHAVE_CONFORMIDADE = "pdfaid:conformance"
IDENTIFICADOR_SRGB = "sRGB IEC61966-2.1"

# Espaço que a marca ocupa em cada arquivo (metadados XMP + perfil de cor), com folga.
RESERVA_BYTES = 16 * 1024

# sRGB (IEC 61966-2-1) com primárias adaptadas ao branco D50, como exige o formato ICC.
_BRANCO_D50 = (0.9642, 1.0, 0.8249)
_PRIMARIAS_D50 = {
    b"rXYZ": (0.4360747, 0.2225045, 0.0139322),
    b"gXYZ": (0.3850649, 0.7168786, 0.0971045),
    b"bXYZ": (0.1430804, 0.0606169, 0.7141733),
}
_PONTOS_CURVA = 1024


def _srgb_para_linear(valor: float) -> float:
    """Função de transferência do sRGB (IEC 61966-2-1)."""
    return valor / 12.92 if valor <= 0.04045 else ((valor + 0.055) / 1.055) ** 2.4


def _xyz(valores: tuple) -> bytes:
    return struct.pack(">3i", *(round(v * 65536) for v in valores))


def perfil_srgb() -> bytes:
    """
    Monta um perfil ICC v2 de sRGB.

    Gerado em código para não depender de arquivo externo no executável Windows. É v2 porque
    o PDF/A-1 não aceita perfis ICC v4.
    """
    nome = IDENTIFICADOR_SRGB.encode("ascii") + b"\0"
    descricao = b"desc" + bytes(4) + struct.pack(">I", len(nome)) + nome + bytes(4 + 4 + 2 + 1 + 67)
    curva = b"curv" + bytes(4) + struct.pack(">I", _PONTOS_CURVA) + b"".join(
        struct.pack(">H", round(_srgb_para_linear(i / (_PONTOS_CURVA - 1)) * 65535))
        for i in range(_PONTOS_CURVA)
    )
    blocos = [
        ((b"desc",), descricao),
        ((b"cprt",), b"text" + bytes(4) + b"Dominio publico\0"),
        ((b"wtpt",), b"XYZ " + bytes(4) + _xyz(_BRANCO_D50)),
        *(((nome_tag,), b"XYZ " + bytes(4) + _xyz(v)) for nome_tag, v in _PRIMARIAS_D50.items()),
        ((b"rTRC", b"gTRC", b"bTRC"), curva),  # os três canais compartilham a mesma curva
    ]

    total_tags = sum(len(tags) for tags, _ in blocos)
    posicao = 128 + 4 + 12 * total_tags
    tabela, dados = struct.pack(">I", total_tags), b""
    for tags, conteudo in blocos:
        for tag in tags:
            tabela += tag + struct.pack(">II", posicao, len(conteudo))
        conteudo += bytes(-len(conteudo) % 4)
        dados += conteudo
        posicao += len(conteudo)

    cabecalho = (
        struct.pack(">I4sI", posicao, bytes(4), 0x02100000)
        + b"mntrRGB XYZ "
        + struct.pack(">6H", 2026, 1, 1, 0, 0, 0)
        + b"acsp"
        + bytes(28)
        + _xyz(_BRANCO_D50)
    ).ljust(128, b"\0")
    return cabecalho + tabela + dados


def tem_marca_pdfa(caminho: Path) -> bool:
    """Informa se o arquivo se identifica como PDF/A. Não valida a conformidade."""
    with pikepdf.open(caminho) as pdf:
        if "/Metadata" not in pdf.Root:
            return False
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            return CHAVE_PARTE in meta


def marcar_pdfa(caminho: Path, versao: int) -> None:
    """
    Grava a identificação PDF/A e o perfil de cor (OutputIntent) no próprio arquivo.

    Só deve ser usada em conteúdo já convertido pelo Ghostscript no modo PDF/A: a marca é uma
    declaração e não corrige um conteúdo fora do padrão.
    """
    if versao not in VERSOES_PDFA:
        raise ValueError(f"Versão PDF/A inválida: {versao}. Use uma de {VERSOES_PDFA}.")

    with pikepdf.open(caminho, allow_overwriting_input=True) as pdf:
        perfil = pdf.make_stream(perfil_srgb(), N=3)
        pdf.Root.OutputIntents = pikepdf.Array([
            pdf.make_indirect(pikepdf.Dictionary(
                Type=pikepdf.Name.OutputIntent,
                S=pikepdf.Name.GTS_PDFA1,  # o mesmo valor vale para todas as partes da norma
                OutputConditionIdentifier=pikepdf.String(IDENTIFICADOR_SRGB),
                Info=pikepdf.String(IDENTIFICADOR_SRGB),
                DestOutputProfile=perfil,
            ))
        ])
        with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
            meta[CHAVE_PARTE] = str(versao)
            meta[CHAVE_CONFORMIDADE] = NIVEL_CONFORMIDADE
        # O PDF/A-1 (base PDF 1.4) proíbe object streams.
        pdf.save(caminho, object_stream_mode=pikepdf.ObjectStreamMode.disable)
