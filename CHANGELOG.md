# Changelog

## [0.2.2] - 2026-12-21

### Corrigido
- **PDF/A sem validade:** com a opção PDF/A ligada, os arquivos divididos (e os de 40 páginas ou mais, comprimidos em blocos) saíam sem a identificação PDF/A, e nenhum trazia o perfil de cor exigido pela norma (ISO 19005). Agora cada arquivo final recebe a identificação e o perfil sRGB (`src/pdfa.py`), e as cores são convertidas para sRGB ou cinza.
- Com PDF/A ligado, a conversão é sempre feita, mesmo que não reduza o tamanho. Antes, o original podia ser devolvido sem conversão.
- Se o Ghostscript não conseguir converter o documento, o Gensai informa o erro em vez de entregar um PDF comum.

### Adicionado
- Testes da saída PDF/A (`tests/test_pdfa.py`). Validação manual com o veraPDF em 21/12/2026: 106 arquivos sintéticos conformes (PDF/A-1b e 2b, com e sem divisão, coloridos e em cinza).
