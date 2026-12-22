#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Testes da saída PDF/A, com PDFs sintéticos. Conferem a identificação e o perfil de cor exigidos
pela ISO 19005; a conformidade completa só é atestada por um validador externo (veraPDF).
"""

import io
import os
import shutil

import fitz
import pikepdf
import pytest
from PIL import ImageCms

from src import battousai
from src.battousai import executar_corte
from src.pdfa import marcar_pdfa, perfil_srgb, tem_marca_pdfa

requer_ghostscript = pytest.mark.skipif(
    not any(shutil.which(c) for c in ("gs", "gswin64c", "gswin32c")), reason="Ghostscript ausente"
)
LADO_IMAGEM = 300


def _criar_pdf(caminho, paginas):
    """PDF com texto numerado e ruído colorido, que quase não comprime e força a divisão."""
    with fitz.open() as doc:
        for i in range(paginas):
            pagina = doc.new_page()
            pagina.insert_text((72, 72), f"Pagina ficticia {i + 1}")
            ruido = fitz.Pixmap(fitz.csRGB, LADO_IMAGEM, LADO_IMAGEM, os.urandom(LADO_IMAGEM**2 * 3), False)
            pagina.insert_image(fitz.Rect(72, 100, 216, 244), pixmap=ruido)
        doc.save(caminho)
    return caminho


def _conferir_pdfa(caminho, versao):
    with pikepdf.open(caminho) as pdf:
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            assert meta["pdfaid:part"] == str(versao)
            assert meta["pdfaid:conformance"] == "B"
        assert len(pdf.Root.OutputIntents) == 1
        assert pdf.Root.OutputIntents[0].DestOutputProfile.N == 3


def _textos(arquivos):
    textos = []
    for arquivo in arquivos:
        with fitz.open(arquivo) as doc:
            textos += [pagina.get_text().strip() for pagina in doc]
    return textos


@requer_ghostscript
@pytest.mark.parametrize("versao", [1, 2])
@pytest.mark.parametrize("cinza", [False, True])
def test_partes_divididas_saem_como_pdfa(tmp_path, versao, cinza):
    entrada, limite_mb = _criar_pdf(tmp_path / "doc.pdf", 12), 0.7
    arquivos = executar_corte(str(entrada), str(tmp_path / "s"), limite_mb=limite_mb, pdfa=versao, cinza=cinza)
    assert len(arquivos) > 1
    for arquivo in arquivos:
        _conferir_pdfa(arquivo, versao)
        assert arquivo.stat().st_size <= limite_mb * 1024 * 1024
    assert _textos(arquivos) == [f"Pagina ficticia {i + 1}" for i in range(12)]


@requer_ghostscript
def test_compressao_em_blocos_paralelos_sai_como_pdfa(tmp_path):
    """A partir de 40 páginas os blocos são remontados, o que também descartava a marca."""
    entrada = _criar_pdf(tmp_path / "doc.pdf", 42)
    arquivos = executar_corte(str(entrada), str(tmp_path / "s"), limite_mb=0, pdfa=1)
    assert len(arquivos) == 1
    _conferir_pdfa(arquivos[0], 1)
    assert len(_textos(arquivos)) == 42


@requer_ghostscript
def test_pdfa_converte_mesmo_sem_reducao_de_tamanho(pdf_teste, tmp_path, monkeypatch):
    """O original não é PDF/A: não pode ser reaproveitado quando a compressão não compensa."""
    monkeypatch.setattr(battousai, "vale_a_pena_comprimir", lambda *_: False)
    _conferir_pdfa(executar_corte(str(pdf_teste), str(tmp_path / "s"), pdfa=1)[0], 1)


@requer_ghostscript
def test_sem_pdfa_nao_marca(pdf_teste, tmp_path):
    assert not tem_marca_pdfa(executar_corte(str(pdf_teste), str(tmp_path / "s"), pdfa=0)[0])


@requer_ghostscript
def test_falha_na_conversao_gera_erro(pdf_teste, tmp_path, monkeypatch):
    monkeypatch.setattr(battousai, "tem_marca_pdfa", lambda _c: False)
    with pytest.raises(RuntimeError, match="PDF/A"):
        executar_corte(str(pdf_teste), str(tmp_path / "s"), pdfa=1)


def test_versao_invalida_e_recusada(pdf_teste):
    with pytest.raises(ValueError):
        marcar_pdfa(pdf_teste, 3)


def test_perfil_de_cor_equivale_ao_srgb_de_referencia():
    """Compara com o sRGB do LittleCMS: diferença de no máximo 1 nível em 255."""
    from PIL import Image

    perfil = ImageCms.ImageCmsProfile(io.BytesIO(perfil_srgb()))
    cores = Image.new("RGB", (6, 1))
    amostra = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (128, 128, 128), (255, 255, 255), (20, 90, 200)]
    cores.putdata(amostra)
    convertida = ImageCms.profileToProfile(cores, perfil, ImageCms.createProfile("sRGB"))
    for x, original in enumerate(amostra):
        assert all(abs(a - b) <= 1 for a, b in zip(original, convertida.getpixel((x, 0))))
