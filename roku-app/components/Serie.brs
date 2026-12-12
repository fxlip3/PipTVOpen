' Página da série.

sub init()
    m.fundo = m.top.findNode("fundo")
    m.rotulo = m.top.findNode("rotulo")
    m.titulo = m.top.findNode("titulo")
    m.meta = m.top.findNode("meta")
    m.resumo = m.top.findNode("resumo")
    m.b1 = m.top.findNode("b1") : m.b1fundo = m.top.findNode("b1fundo")
    m.b2 = m.top.findNode("b2") : m.b2fundo = m.top.findNode("b2fundo")
    m.botoes = m.top.findNode("botoes")
    m.temps = m.top.findNode("temps")
    m.tempsTitulo = m.top.findNode("tempsTitulo")
    m.eps = m.top.findNode("eps")
    m.epsTitulo = m.top.findNode("epsTitulo")
    dica = m.top.findNode("dica")
    dica.text = tx("series_back")
    dica.font = fonte("Manrope-Bold.ttf", 15)
    m.b2.text = tx("from_start")
    m.tempsTitulo.text = tx("seasons_label")

    m.rotulo.font = fonte("Manrope-ExtraBold.ttf", 14)
    m.titulo.font = fonte("Sora-ExtraBold.ttf", 58)
    m.meta.font = fonte("Manrope-Bold.ttf", 16)
    m.resumo.font = fonte("Manrope-Medium.ttf", 18)
    m.b1.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.b2.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.tempsTitulo.font = fonte("Manrope-ExtraBold.ttf", 13)
    m.epsTitulo.font = fonte("Manrope-ExtraBold.ttf", 13)
    m.temps.font = fonte("Manrope-Bold.ttf", 17)
    m.temps.focusedFont = fonte("Manrope-ExtraBold.ttf", 17)

    m.temps.observeField("itemFocused", "aoFocarTemporada")
    m.temps.observeField("itemSelected", "aoEscolherTemporada")
    m.eps.observeField("rowItemSelected", "aoEscolherEp")

    m.dados = invalid
    m.temp = 0
    m.zona = "botoes"
    m.botao = 0
end sub

sub aoAbrir()
    m.pedido = m.top.abrir
    m.zona = "botoes"
    m.botao = 0
    m.dados = invalid
    ' nada do título anterior fica na tela enquanto este carrega (ou se não carregar)
    m.rotulo.text = ""
    m.titulo.text = ""
    m.meta.text = ""
    m.fundo.uri = ""
    m.botoes.visible = false
    m.temps.content = invalid
    m.temps.visible = false
    m.tempsTitulo.visible = false
    m.eps.content = invalid
    m.epsTitulo.text = ""
    m.resumo.text = tx("loading")
    buscar()
end sub

sub buscar()
    if m.pedido = invalid then return
    m.tarefa = novaApi("api/title/" + m.pedido.titulo_id, "aoCarregar")
end sub

sub aoCarregar()
    t = m.tarefa
    if t.erro <> "" or t.resposta = invalid then
        if t.falha = "rede" then
            m.top.acao = { acao: "semServidor" }    ' a cena principal mostra a tela de conexão e depois volta aqui
        else if m.dados = invalid then
            if t.erro = "HTTP 404" then
                m.resumo.text = tx("title_gone")
            else
                m.resumo.text = txn("title_error", t.erro)
            end if
        end if
        return
    end if
    primeiraVez = (m.dados = invalid)
    m.dados = t.resposta
    m.botoes.visible = true
    temps = m.dados.seasons
    if primeiraVez then
        m.temp = 0
        for i = 0 to temps.Count() - 1
            if temps[i].season_id = m.pedido.temp_id then m.temp = i
        end for
    end if
    ' lista de temporadas (some quando só há uma)
    lista = CreateObject("roSGNode", "ContentNode")
    for each tp in temps
        item = lista.createChild("ContentNode")
        item.title = tp.name
    end for
    m.temps.content = lista
    m.temps.jumpToItem = m.temp
    unica = temps.Count() < 2
    m.temps.visible = not unica
    m.tempsTitulo.visible = not unica
    ' a fileira de episódios vai até a borda direita da tela (1280)
    if unica then
        m.eps.translation = [56, 428]
        m.eps.itemSize = [1224, 232]
        m.top.findNode("epsTitulo").translation = [56, 392]
    else
        m.eps.translation = [356, 428]
        m.eps.itemSize = [924, 232]
        m.top.findNode("epsTitulo").translation = [356, 392]
    end if
    mostrarTemporada(primeiraVez)
    ' só pega o foco se esta tela estiver à mostra (o usuário pode ter voltado antes de a resposta chegar)
    if m.top.visible then aplicarFoco()
end sub

sub mostrarTemporada(focarProximo as Boolean)
    tp = m.dados.seasons[m.temp]
    if tp.series <> "" then
        m.rotulo.text = UCase(tp.series)
    else if tp.kind = "movie" then
        m.rotulo.text = tx("movie_label")
    else
        m.rotulo.text = tx("series_label")
    end if
    m.titulo.text = tp.name
    m.meta.text = metaCard(tp)
    m.resumo.text = tp.overview
    m.fundo.uri = urlDe(tp.backdrop)
    p = tp.up_next
    filme = (tp.kind = "movie")             ' a film has no "Ep. 1"
    if p.progress > 0 and p.progress < 1 then
        if filme then m.b1.text = tx("continue") else m.b1.text = txn("continue_ep_n", p.number.toStr())
    else
        if filme then m.b1.text = tx("watch") else m.b1.text = txn("watch_ep_n", p.number.toStr())
    end if
    if tp.kind = "movie" then m.epsTitulo.text = tx("movie_label") else m.epsTitulo.text = txn("episodes_count", tp.episodes.Count().toStr())
    raiz = CreateObject("roSGNode", "ContentNode")
    linha = raiz.createChild("ContentNode")
    idxProx = 0
    for i = 0 to tp.episodes.Count() - 1
        ep = tp.episodes[i]
        c = linha.createChild("ContentNode")
        c.addFields({ ep: ep, filme: filme })
        c.HDPosterUrl = urlDe(ep.thumb)
        if ep.id = p.id then idxProx = i
    end for
    m.eps.content = raiz
    if focarProximo then m.eps.jumpToRowItem = [0, idxProx]
    atualizarBotoes()
end sub

sub atualizarBotoes()
    if m.zona = "botoes" and m.botao = 0 then pintarBotao(m.b1fundo, m.b1, "foco") else pintarBotao(m.b1fundo, m.b1, "primario")
    if m.zona = "botoes" and m.botao = 1 then pintarBotao(m.b2fundo, m.b2, "foco") else pintarBotao(m.b2fundo, m.b2, "normal")
end sub

sub aplicarFoco()
    if m.dados <> invalid and m.zona = "temps" then
        m.temps.setFocus(true)
    else if m.dados <> invalid and m.zona = "eps" then
        m.eps.setFocus(true)
    else
        ' Foco na própria tela (botões). A Roku não tira o foco de um filho quando se pede o foco para o pai:
        ' é preciso soltar as listas antes, senão as teclas continuam indo para elas.
        m.temps.setFocus(false)
        m.eps.setFocus(false)
        m.top.setFocus(true)
    end if
    atualizarBotoes()
end sub

sub aoAtivar()
    aplicarFoco()
end sub

sub aoFocarTemporada()
    if m.dados = invalid or m.zona <> "temps" then return
    i = m.temps.itemFocused
    if i < 0 or i = m.temp then return
    m.temp = i
    mostrarTemporada(true)
end sub

sub aoEscolherTemporada()
    m.zona = "eps"
    aplicarFoco()
end sub

sub aoEscolherEp()
    posi = m.eps.rowItemSelected
    ep = m.dados.seasons[m.temp].episodes[posi[1]]
    tocar(ep.id, false)
end sub

sub tocar(epId as String, doInicio as Boolean)
    tp = m.dados.seasons[m.temp]
    m.top.acao = { acao: "tocar", titulo_id: m.dados.id, temp_id: tp.season_id, ep_id: epId, doInicio: doInicio }
end sub

function onKeyEvent(tecla as String, apertou as Boolean) as Boolean
    if not apertou or m.dados = invalid then return false
    tp = m.dados.seasons[m.temp]
    if m.zona = "botoes" then
        if tecla = "left" then
            m.botao = 0
        else if tecla = "right" then
            m.botao = 1
        else if tecla = "down" then
            m.zona = "eps"
        else if tecla = "OK" then
            if m.botao = 0 then tocar(tp.up_next.id, false) else tocar(tp.episodes[0].id, true)
            return true
        else
            return tecla = "up"
        end if
        aplicarFoco()
        return true
    else if m.zona = "eps" then
        if tecla = "up" then
            m.zona = "botoes"
        else if tecla = "left" and m.temps.visible then
            m.zona = "temps"
        else
            return false
        end if
        aplicarFoco()
        return true
    else if m.zona = "temps" then
        if tecla = "right" then
            m.zona = "eps"
        else if tecla = "up" then
            m.zona = "botoes"
        else
            return false
        end if
        aplicarFoco()
        return true
    end if
    return false
end function
