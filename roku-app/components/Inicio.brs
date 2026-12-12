' Tela inicial do PipTV.

sub init()
    m.linhas = m.top.findNode("linhas")
    m.botoes = m.top.findNode("botoes")
    m.b1 = m.top.findNode("b1") : m.b1fundo = m.top.findNode("b1fundo")
    m.b2 = m.top.findNode("b2") : m.b2fundo = m.top.findNode("b2fundo")
    m.rotulo = m.top.findNode("rotulo")
    m.titulo = m.top.findNode("titulo")
    m.meta = m.top.findNode("meta")
    m.resumo = m.top.findNode("resumo")
    m.extra = m.top.findNode("extra")
    m.aviso = m.top.findNode("aviso")
    m.relogio = m.top.findNode("relogio")
    m.fundos = [m.top.findNode("fundoA"), m.top.findNode("fundoB")]
    m.fundoAtual = 0
    m.fundoPendente = ""
    m.anim = m.top.findNode("anim")
    m.entra = m.top.findNode("entra")
    m.sai = m.top.findNode("sai")
    m.atraso = m.top.findNode("atraso")

    m.rotulo.font = fonte("Manrope-ExtraBold.ttf", 14)
    m.titulo.font = fonte("Sora-ExtraBold.ttf", 58)
    m.meta.font = fonte("Manrope-Bold.ttf", 16)
    m.resumo.font = fonte("Manrope-Medium.ttf", 18)
    m.extra.font = fonte("Manrope-Bold.ttf", 16)
    m.b1.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.b2.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.aviso.font = fonte("Manrope-Bold.ttf", 20)
    m.relogio.font = fonte("Manrope-Bold.ttf", 20)
    m.linhas.rowLabelFont = fonte("Manrope-ExtraBold.ttf", 19)
    m.b2.text = tx("home_more")

    m.linhas.observeField("rowItemFocused", "aoFocarItem")
    m.linhas.observeField("rowItemSelected", "aoEscolherItem")
    m.atraso.observeField("fire", "aoAtraso")
    for each f in m.fundos
        f.observeField("loadStatus", "aoCarregarFundo")
    end for
    tique = m.top.findNode("tique")
    tique.observeField("fire", "atualizarRelogio")
    tique.control = "start"
    atualizarRelogio()
    ' com a biblioteca vazia (ou uma resposta estranha) a tela pergunta de novo sozinha, de tempos em tempos
    m.confere = m.top.findNode("confere")
    m.confere.observeField("fire", "aoConferir")

    m.zona = "hero"
    m.botao = 0
    m.destaque = invalid
    m.erro = false
    m.vazia = false
    m.carregou = false
end sub

sub aoConferir()
    if m.top.visible and (m.erro or m.vazia) then carregar()
end sub

sub atualizarRelogio()
    d = CreateObject("roDateTime")
    d.ToLocalTime()
    h = d.GetHours() : mi = d.GetMinutes()
    m.relogio.text = Right("0" + h.toStr(), 2) + ":" + Right("0" + mi.toStr(), 2)
end sub

sub carregar()
    m.tarefa = novaApi("api/home", "aoCarregar")
end sub

sub aoCarregar()
    t = m.tarefa
    if t.erro <> "" or t.resposta = invalid then
        if t.falha = "rede" then
            m.top.acao = { acao: "semServidor" }    ' a cena principal mostra a tela de conexão
        else
            mostrarErro(t.erro)
        end if
        return
    end if
    m.erro = false
    m.aviso.visible = false
    r = t.resposta
    m.vazia = (r.featured = invalid)
    if m.vazia then
        mostrarVazia()
        return
    end if
    m.confere.control = "stop"
    antes = focoAtual()
    raiz = CreateObject("roSGNode", "ContentNode")
    tamanhos = [] : alturas = [] : espacos = []
    for each l in r.rows
        linha = raiz.createChild("ContentNode")
        linha.title = l.name
        linha.addFields({ fileira: l.id })
        itens = l.cards
        estilo = l.style
        if itens.Count() = 0 then
            itens = [{ vazio: true, name: "" }]
            estilo = "vazio"
        end if
        for each it in itens
            c = linha.createChild("ContentNode")
            c.addFields({ card: it, estilo: estilo })
            c.title = it.name
            if estilo = "landscape" and it.landscape <> invalid then
                c.HDPosterUrl = urlDe(it.landscape)
            else if it.poster <> invalid then
                c.HDPosterUrl = urlDe(it.poster)
            end if
        end for
        if estilo = "landscape" then
            tamanhos.push([288, 162]) : alturas.push(162 + 54)
        else if estilo = "vazio" then
            tamanhos.push([420, 120]) : alturas.push(120 + 54)
        else
            tamanhos.push([160, 240]) : alturas.push(240 + 54)
        end if
        espacos.push([18, 0])
    end for
    m.linhas.rowItemSize = tamanhos
    m.linhas.rowHeights = alturas
    m.linhas.rowItemSpacing = espacos
    m.linhas.content = raiz
    restaurarFoco(antes, raiz)
    m.destaque = r.featured
    m.linhas.visible = true
    if m.zona = "hero" then mostrarInfo(m.destaque)
    atualizarBotoes()
    ' só pega o foco se esta tela estiver à mostra (a resposta pode chegar com outra tela aberta por cima)
    if m.top.visible then aplicarFoco()
end sub

' O computador respondeu, mas não o que se esperava (um defeito, não falta de conexão).
sub mostrarErro(erro as String)
    m.erro = true
    m.linhas.visible = false
    m.botoes.visible = false
    m.rotulo.text = tx("home_error_label")
    m.titulo.text = "PipTV"
    m.meta.text = ""
    m.extra.text = ""
    m.resumo.text = txn("home_error_text", erro)
    m.confere.control = "start"
    if m.top.visible then focarTela()    ' o OK tem que chegar nesta tela, não na lista escondida
end sub

' Biblioteca vazia: explica o que fazer e continua perguntando (o que for adicionado no computador aparece sozinho).
sub mostrarVazia()
    m.linhas.visible = false
    m.linhas.content = invalid
    m.botoes.visible = false
    m.destaque = invalid
    m.zona = "hero"
    m.rotulo.text = tx("library_label")
    m.titulo.text = tx("home_empty_title")
    m.meta.text = ""
    m.extra.text = ""
    m.resumo.text = tx("home_empty_text")
    m.confere.control = "start"
    if m.top.visible then focarTela()
end sub

sub mostrarInfo(card as Dynamic)
    if card = invalid then
        m.rotulo.text = tx("library_label")
        m.titulo.text = tx("home_empty_title")
        m.meta.text = ""
        m.resumo.text = tx("home_empty_short")
        m.extra.text = ""
        return
    end if
    if card.DoesExist("vazio") then
        m.rotulo.text = tx("library_label")
        m.titulo.text = tx("movies_title")
        m.meta.text = tx("movies_none")
        m.resumo.text = tx("movies_none_text")
        m.extra.text = ""
        return
    end if
    if card.series <> "" then
        m.rotulo.text = UCase(card.series)
    else if card.kind = "movie" then
        m.rotulo.text = tx("movie_label")
    else
        m.rotulo.text = tx("series_label")
    end if
    m.titulo.text = card.name
    m.meta.text = metaCard(card)
    m.resumo.text = card.overview
    m.extra.text = extraCard(card)
    m.fundoPendente = urlDe(card.backdrop)
    m.atraso.control = "stop"
    m.atraso.control = "start"
end sub

' Só troca o fundo quando o foco para por um instante (rolar rápido não pede imagem grande à toa).
sub aoAtraso()
    trocarFundo(m.fundoPendente)
end sub

sub trocarFundo(uri as String)
    atual = m.fundos[m.fundoAtual]
    if uri = "" or atual.uri = uri then return
    novo = m.fundos[1 - m.fundoAtual]
    novo.opacity = 0
    novo.uri = uri
    if novo.loadStatus = "ready" then aoCarregarFundo()
end sub

sub aoCarregarFundo()
    novo = m.fundos[1 - m.fundoAtual]
    if novo.loadStatus <> "ready" or novo.uri <> m.fundoPendente then return
    m.entra.fieldToInterp = novo.id + ".opacity"
    m.sai.fieldToInterp = m.fundos[m.fundoAtual].id + ".opacity"
    m.fundoAtual = 1 - m.fundoAtual
    m.anim.control = "start"
end sub

sub atualizarBotoes()
    if m.destaque = invalid or m.erro then
        m.botoes.visible = false
        return
    end if
    p = m.destaque.up_next
    filme = (m.destaque.kind = "movie")     ' a film has no "Ep. 1"
    if p <> invalid and p.progress > 0 and p.progress < 1 then
        if filme then m.b1.text = tx("continue") else m.b1.text = txn("continue_ep_n", p.number.toStr())
    else if p <> invalid and not filme then
        m.b1.text = txn("watch_ep_n", p.number.toStr())
    else
        m.b1.text = tx("watch")
    end if
    m.botoes.visible = (m.zona = "hero")
    if m.zona = "hero" and m.botao = 0 then pintarBotao(m.b1fundo, m.b1, "foco") else pintarBotao(m.b1fundo, m.b1, "primario")
    if m.zona = "hero" and m.botao = 1 then pintarBotao(m.b2fundo, m.b2, "foco") else pintarBotao(m.b2fundo, m.b2, "normal")
end sub

sub aplicarFoco()
    if m.zona = "linhas" and m.linhas.content <> invalid then
        m.linhas.setFocus(true)
    else
        focarTela()
    end if
end sub

' Foco na própria tela (botões do destaque). A Roku não tira o foco de um filho quando se pede o foco
' para o pai: é preciso soltar a lista antes, senão as teclas continuam indo para ela.
sub focarTela()
    m.linhas.setFocus(false)
    m.top.setFocus(true)
end sub

' Onde o foco está nas fileiras: { fileira: id da fileira, temporada: id do cartão }.
function focoAtual() as Dynamic
    posi = m.linhas.rowItemFocused
    if posi = invalid or m.linhas.content = invalid then return invalid
    if posi.Count() < 2 then return invalid
    linha = m.linhas.content.getChild(posi[0])
    if linha = invalid then return invalid
    fileira = ""
    if linha.fileira <> invalid then fileira = linha.fileira
    temporada = ""
    item = linha.getChild(posi[1])
    if item <> invalid then
        if item.card <> invalid then
            if item.card.DoesExist("season_id") then temporada = item.card.season_id
        end if
    end if
    return { fileira: fileira, temporada: temporada }
end function

' Depois de trocar o conteúdo, a lista esquece onde estava: volta para o mesmo cartão da mesma fileira.
' "Continuar assistindo" é reordenada (o mais recente vem primeiro), então nela volta para o começo.
sub restaurarFoco(antes as Dynamic, raiz as Object)
    fi = 0
    col = 0
    if antes <> invalid then
        for i = 0 to raiz.getChildCount() - 1
            linha = raiz.getChild(i)
            if linha.fileira = antes.fileira then
                fi = i
                if antes.fileira <> "continue" then
                    for j = 0 to linha.getChildCount() - 1
                        card = linha.getChild(j).card
                        if card <> invalid then
                            if card.DoesExist("season_id") then
                                if card.season_id = antes.temporada then col = j
                            end if
                        end if
                    end for
                end if
                exit for
            end if
        end for
    end if
    m.linhas.jumpToRowItem = [fi, col]
end sub

sub aoAtivar()
    if not m.carregou then
        m.carregou = true
        carregar()
    end if
    aplicarFoco()
end sub

sub aoFocarItem()
    if m.zona <> "linhas" then return
    mostrarInfo(itemFocado())
end sub

function itemFocado() as Dynamic
    posi = m.linhas.rowItemFocused
    if posi = invalid or m.linhas.content = invalid then return invalid
    linha = m.linhas.content.getChild(posi[0])
    if linha = invalid then return invalid
    item = linha.getChild(posi[1])
    if item = invalid then return invalid
    return item.card
end function

sub aoEscolherItem()
    posi = m.linhas.rowItemSelected
    linha = m.linhas.content.getChild(posi[0])
    item = linha.getChild(posi[1])
    card = item.card
    if card.DoesExist("vazio") then return
    if item.estilo = "landscape" or card.kind = "movie" then
        tocar(card)
    else
        m.top.acao = { acao: "serie", titulo_id: card.title_id, temp_id: card.season_id }
    end if
end sub

sub tocar(card as Object)
    m.top.acao = { acao: "tocar", titulo_id: card.title_id, temp_id: card.season_id, ep_id: card.up_next.id, doInicio: false }
end sub

function onKeyEvent(tecla as String, apertou as Boolean) as Boolean
    if not apertou then return false
    if m.erro or m.vazia then
        if tecla = "OK" then
            carregar()
            return true
        end if
        return false
    end if
    if m.zona = "hero" then
        if tecla = "left" and m.botao = 1 then
            m.botao = 0
        else if tecla = "right" and m.botao = 0 then
            m.botao = 1
        else if tecla = "down" and m.linhas.content <> invalid then
            m.zona = "linhas"
            m.botoes.visible = false
            aplicarFoco()
            mostrarInfo(itemFocado())
            return true
        else if tecla = "OK" and m.destaque <> invalid then
            if m.botao = 0 then
                tocar(m.destaque)
            else
                m.top.acao = { acao: "serie", titulo_id: m.destaque.title_id, temp_id: m.destaque.season_id }
            end if
            return true
        else
            return tecla = "left" or tecla = "right" or tecla = "up"
        end if
        atualizarBotoes()
        return true
    end if
    ' nas fileiras: o que a lista não usou
    if tecla = "up" or (tecla = "back" and m.zona = "linhas") then
        m.zona = "hero"
        m.botao = 0
        atualizarBotoes()
        mostrarInfo(m.destaque)
        aplicarFoco()
        return true
    end if
    return false
end function
