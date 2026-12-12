# PipTV

**Seus vídeos na TV, com cara de streaming.** &nbsp; [English](README.md)

O PipTV pega os vídeos que estão no seu PC, prepara para a TV tocar direto e mostra tudo numa Roku TV com
capas, temporadas, "continuar assistindo", "pular abertura" e "próximo episódio".

**Por que ele existe.** Eu fiz o PipTV porque queria assistir na minha TV os vídeos do meu computador, e isso era
mais difícil do que deveria. Mandar um vídeo para uma Roku TV não é simples, nunca tinha um pen drive por perto,
algumas coisas que eu queria ver não estavam em nenhum streaming, e nenhum cabo HDMI chegava do PC até a TV. Me
empolguei com a ideia e acabei criando a solução inteira, para usar em casa. Ela está aqui caso seja útil para mais
alguém. Mais sobre ele, em palavras simples: a [página do projeto](docs/index.html).

<p align="center">
  <a href="docs/img/home.pt.png"><img src="docs/img/home.pt.png" width="32%" alt="Início: o PipTV ligado, com a biblioteca e a TV conectada"></a>
  <a href="docs/img/add.pt.png"><img src="docs/img/add.pt.png" width="32%" alt="Adicionar: cada vídeo marcado como só copiar ou precisa converter, com o motivo"></a>
  <a href="docs/img/library.pt.png"><img src="docs/img/library.pt.png" width="32%" alt="Biblioteca: uma grade de capas"></a>
  <br><sub>A janela do programa, com vídeos de exemplo (os títulos e as capas são inventados).</sub>
</p>

Ele também cuida bem de um caso que as ferramentas comuns resolvem mal: **anime e filmes com legenda estilizada**
(legendas ASS com letreiros). A Roku não desenha esse tipo de legenda, então o PipTV grava a legenda na
imagem antes, com as fontes originais, numa qualidade [medida contra o original](docs/quality.md).

> **Situação: começo do desenvolvimento.** O conversor, o servidor, o app da Roku e a janela do programa
> funcionam. Ainda falta, para ficar fácil para qualquer pessoa: o instalador. Veja o [Roteiro](#roteiro).
> Hoje ainda é preciso instalar o Python por conta própria. O app da TV achar o computador sozinho já rodou
> numa Roku TV de verdade.

## Como funciona

1. **Converter.** O PipTV olha cada vídeo e decide sozinho:
   - a TV já toca → o vídeo é só copiado, em segundos;
   - 10-bit, HEVC, AV1, 4K ou HDR → convertido para H.264 pela placa de vídeo (NVIDIA, AMD ou Intel) ou pelo processador;
   - legenda estilizada ou de imagem → gravada na imagem; legenda simples → fica separada, liga e desliga na TV;
   - mais de um áudio → todos ficam, e dá para trocar na TV.
2. **Ligar.** Um servidor pequeno no PC entrega o catálogo e os arquivos para a TV. Ele só roda enquanto você
   deixar ligado: nada vira serviço e nada inicia junto com o computador. Só o app da TV instalado pelo seu PipTV
   consegue ver a biblioteca: o PipTV cria uma senha própria e coloca dentro do app, então ninguém digita nada, e
   os outros aparelhos da rede não veem nada.
3. **Assistir.** Abra o app PipTV na TV.

Capas e resumos ficam por sua conta, de três jeitos: pelo [TMDB](https://www.themoviedb.org) com a sua
própria chave gratuita, com imagens e textos seus, ou sem nada (o PipTV usa quadros do vídeo e o nome dos arquivos).

## Requisitos

- Windows 10 ou 11 (outros sistemas não foram testados)
- [Python 3.11+](https://www.python.org/downloads/) e [FFmpeg](https://ffmpeg.org) (`winget install Gyan.FFmpeg`)
- Uma Roku TV ou aparelho Roku em [modo desenvolvedor](https://developer.roku.com/docs/developer-program/getting-started/developer-setup.md), na mesma rede do PC

## Como usar hoje

```powershell
git clone <este repositório>
cd PipTVOpen
pip install -e .

python -m piptv                                      # abre o programa (ou dê dois cliques em PipTV.pyw)
```

Na janela: **Início** liga e desliga o PipTV, conecta a TV (um assistente acha a Roku na sua rede e instala o
app nela) e confere a conexão quando algo não funciona, **Adicionar** recebe os vídeos que você arrasta, diz
em palavras simples o que será feito com cada um e põe tudo na biblioteca, **Biblioteca** mostra os títulos como
na TV e deixa trocar nomes, resumos, capas, títulos de episódio e miniaturas (ou remover, para a Lixeira),
**Ajustes** tem a pasta da biblioteca, o idioma e o jeito de conseguir as capas.

Se você já tem uma coleção organizada para Kodi ou Jellyfin, os arquivos `.nfo`, `poster.jpg` e `fanart.jpg`
dela são aproveitados como estão.

As mesmas coisas pela linha de comando:

```powershell
python -m piptv info                                 # onde o PipTV guarda os arquivos
python -m piptv encoders                             # quais codificadores de vídeo funcionam neste PC
python -m piptv convert "D:\Videos\Minha Série" --list   # mostra o que seria feito, sem converter
python -m piptv convert "D:\Videos\Minha Série" --output "%USERPROFILE%\Videos\PipTV\Minha Série"
python -m piptv serve                                # liga o servidor (Ctrl+C desliga)
```

Pastas da biblioteca:

```
Videos\PipTV\
├─ Minha Série\             série com uma temporada
│  ├─ Minha Série - 01 [TV].mp4
│  └─ info.json             opcional: nome, ano, resumo, títulos dos episódios
├─ Série Longa\
│  ├─ Primeiro Arco\        uma pasta por temporada
│  └─ Segundo Arco\
└─ Um Filme (2019)\
   ├─ Um Filme [TV].mkv
   ├─ poster.jpg            opcional
   └─ fanart.jpg            opcional
```

Passo a passo, para quem nunca fez nada disso: o [guia](docs/guia.pt-BR.md).

Para pôr o app na TV, clique em **Conectar a TV** na tela Início: o assistente mostra como ativar o modo
desenvolvedor, acha a TV, pede a senha de desenvolvedor e instala o app. Depois disso o app acha o computador
sozinho toda vez (e diz o que fazer quando não acha). O mesmo pela linha de comando, com o endereço da TV e a
senha de desenvolvedor no `config.json` (o lugar dele aparece em `python -m piptv info`):

```json
{ "roku": { "ip": "192.168.0.50", "password": "sua senha de desenvolvedor" } }
```

```powershell
python -m piptv roku install
```

## Roteiro

- [x] Conversor: decisões automáticas, NVIDIA e processador, legenda separada ou gravada, vários áudios
- [ ] Placas AMD e Intel testadas e medidas em hardware de verdade
- [x] Servidor e app da Roku: tela inicial, temporadas, progresso, pular abertura, próximo episódio
- [x] Um programa só, com janela amigável: adicionar vídeos arrastando e ver em palavras simples o que será feito
- [x] Editor da biblioteca: capas, resumos e títulos de episódio sem mexer em arquivo
- [x] Assistente da TV: achar a TV, instalar o app, conferir a conexão (firewall, rede "Pública", VPN)
- [x] O app da TV acha o PC sozinho e explica o que está errado (rodou numa Roku TV)
- [ ] Instalador com tudo dentro, em português e inglês
- [ ] Outras TVs: versão web e DLNA

A conversão por placas AMD (AMF) e Intel (Quick Sync) está implementada e é detectada sozinha, mas ainda não
rodou em hardware de verdade e a qualidade não foi medida ([detalhes](docs/quality.md)). Se você tem uma dessas
placas, seus resultados são bem-vindos.

## Desenvolvimento

```powershell
pip install -e ".[dev]"
python -m pytest        # os vídeos de teste são gerados pelo ffmpeg; não precisa de nada com direitos autorais
python -m ruff check .
python tools/ui_shots.py capturas   # uma imagem de cada tela da janela, com vídeos de exemplo
```

Os testes da janela comandam a página num Microsoft Edge sem janela, pelo Playwright (são pulados onde um dos
dois não existir).

Organização: `piptv/` (o programa; `piptv/app/` é a janela), `roku-app/` (o app em BrightScript/SceneGraph),
`tests/`, `tools/`, `docs/`.

## Licença

[GPL-3.0-or-later](LICENSE). Fontes e outros componentes: [THIRD_PARTY.md](THIRD_PARTY.md).

O PipTV é para os seus próprios vídeos. Este produto usa a API do TMDB, mas não é endossado nem certificado
pelo TMDB. Roku é marca da Roku, Inc.; o PipTV não tem vínculo com a Roku.
