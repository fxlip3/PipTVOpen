# Guia do PipTV

[English](guide.md)

O PipTV mostra na sua TV Roku os vídeos que estão no seu computador, com capas, temporadas e "continuar
assistindo". Este guia vai do zero até o primeiro vídeo na TV.

> O PipTV ainda está no começo: por enquanto rodou em um computador e uma Roku TV. Se algo não funcionar,
> conte na página de problemas do projeto, [Issues](https://github.com/fxlip3/PipTVOpen/issues) (veja [Pedir ajuda](#pedir-ajuda)).

## O que você precisa

- Um computador com Windows 10 ou 11.
- Uma TV Roku (ou um aparelho Roku ligado na TV).
- A TV e o computador **no mesmo roteador**, por Wi-Fi ou cabo. Rede de "convidados" não serve.

Nada do PipTV fica rodando escondido: ele só funciona enquanto a janela está aberta e ligada. Fechou a janela,
desligou tudo.

## Instalar o PipTV no computador

1. Baixe o **PipTV-Setup** na [versão mais recente](https://github.com/fxlip3/PipTVOpen/releases/latest) (em "Assets").
2. Abra o arquivo. O PipTV ainda não tem assinatura digital, então o Windows pode mostrar *"O Windows protegeu o
   computador"*: clique em **Mais informações** e depois em **Executar assim mesmo**.
3. Siga o instalador. Ele instala só para o seu usuário (não pede senha de administrador) e já traz tudo o que o
   PipTV precisa. No fim, abra o **PipTV** (ele também fica no menu Iniciar).

## 1. Conectar a TV (só na primeira vez)

Na tela **Início**, clique em **Conectar a TV**. O assistente tem quatro passos:

1. **Preparar a TV.** O PipTV não está na loja da Roku; para receber um app assim a TV tem o "modo
   desenvolvedor", que é oficial e gratuito. No controle da TV aperte, sem pressa: **Início 3 vezes, para cima
   2 vezes, direita, esquerda, direita, esquerda, direita**. Na tela que abrir (em inglês), escolha *Enable
   installer and restart*, aceite o contrato e invente uma senha. A TV reinicia.
2. **Achar a TV.** O PipTV procura as TVs Roku da sua rede. Clique na sua. Se ela não aparecer, digite o
   endereço dela (na TV: *Configurações > Rede > Sobre*).
3. **Senha.** Digite a senha que você inventou no passo 1. O PipTV testa na hora.
4. **Instalar.** O app vai para a TV e abre sozinho.

Daí em diante o app **PipTV** fica na tela inicial da TV, junto com os outros.

## 2. Adicionar vídeos

Na tela **Adicionar**, arraste os vídeos (ou uma pasta inteira) para a janela. Para cada um o PipTV diz, em
palavras simples, o que vai fazer:

- **Só copiar**: a TV já toca esse vídeo. Leva segundos.
- **Precisa converter**: a TV não toca esse formato, ou a legenda é do tipo "desenhada" (comum em anime) e precisa ser
  gravada na imagem. O tempo estimado aparece antes de começar.

Confira o nome que o PipTV deu ao título (filme ou série) e clique em **Adicionar à biblioteca**. **Os seus arquivos originais
nunca são alterados**: o PipTV faz uma cópia própria para a TV, na pasta da biblioteca.

## 3. Assistir

1. No computador, clique em **Ligar**.
2. Na TV, abra o app **PipTV**. Ele acha o computador sozinho.

Para parar, clique em **Desligar** ou feche a janela.

## Capas e resumos

Na tela **Biblioteca** o PipTV pergunta como você quer as capas e os resumos:

- **Buscar na internet**: vêm do site TMDB, com uma chave gratuita que é sua. O PipTV mostra como criar.
- **Eu mesmo coloco**: você escolhe as imagens e escreve os textos.
- **Deixar simples**: o PipTV usa cenas do próprio vídeo e o nome do arquivo.

Em qualquer caso dá para clicar num título e trocar nome, resumo, capa, e o título e a imagem de cada episódio.
"Remover" manda para a Lixeira do Windows.

## A TV não encontra o computador

Na TV aparece "Não encontrei o PipTV". Quase sempre é uma destas:

1. **O PipTV está desligado.** Abra o PipTV no computador e clique em Ligar. A TV continua procurando e entra
   sozinha.
2. **O firewall do Windows está bloqueando.** Na primeira vez que você liga o PipTV, o Windows pergunta se
   permite: responda *Permitir*. Se você respondeu *Cancelar*, dá para consertar (veja abaixo).
3. **Redes diferentes.** A TV e o computador precisam estar no mesmo roteador.
4. **VPN ligada no computador.** Desligue e tente de novo.

No PipTV, na tela Início, clique em **Não está funcionando?**. Ele confere tudo isso e diz o que encontrou, com
um botão para abrir a tela certa do Windows quando há algo a mudar. Ele não altera nada sozinho.

Se nada disso resolver, a TV tem a opção **Digitar o endereço**: o número a digitar aparece na tela Início do
PipTV, quando ele está ligado.

## Pedir ajuda

Em **Ajustes**, clique em **Copiar relatório do problema** e cole o texto ao pedir ajuda em
[Issues](https://github.com/fxlip3/PipTVOpen/issues), a página de problemas do projeto (é preciso uma conta gratuita no GitHub). Ele não leva nomes de vídeos, endereços, pastas nem
senhas.

## Perguntas comuns

**Preciso deixar o computador ligado?** Sim, enquanto assiste: os vídeos ficam no computador. O PipTV não deixa
o computador dormir no meio de um filme.

**O modo desenvolvedor estraga a TV?** Não: é um recurso da própria Roku e pode ser desligado na mesma tela
em que foi ligado. Ele guarda um app por vez: se você instalar outro app de desenvolvedor, ele substitui o PipTV.

**Meus vídeos vão para a internet?** Não. Tudo fica dentro da sua casa. A única coisa que sai, e só se você
escolher "Buscar na internet", é o nome do filme ou da série para procurar a capa.

**Por que a legenda precisa ser "gravada"?** A Roku só sabe desenhar legendas simples. Legendas com letreiros,
cores e posições (as de fansub) viram bagunça nela; gravadas na imagem, ficam exatamente como foram feitas.
