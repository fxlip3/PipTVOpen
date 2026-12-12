sub init()
    m.base = m.top.findNode("base")
    m.img = m.top.findNode("img")
    m.grad = m.top.findNode("grad")
    m.nome = m.top.findNode("nome")
    m.sub = m.top.findNode("sub")
    m.vazio = m.top.findNode("vazio")
    m.selo = m.top.findNode("selo")
    m.seloFundo = m.top.findNode("seloFundo")
    m.seloTxt = m.top.findNode("seloTxt")
    m.barra = m.top.findNode("barra")
    m.barraFundo = m.top.findNode("barraFundo")
    m.nome.font = criarFonte("Sora-ExtraBold.ttf", 14)
    m.sub.font = criarFonte("Manrope-Bold.ttf", 12)
    m.vazio.font = criarFonte("Manrope-Bold.ttf", 15)
    m.seloTxt.font = criarFonte("Manrope-ExtraBold.ttf", 11)
end sub

function criarFonte(arquivo as String, tamanho as Integer) as Object
    f = CreateObject("roSGNode", "Font")
    f.uri = "pkg:/fonts/" + arquivo
    f.size = tamanho
    return f
end function

sub aoTamanho()
    w = m.top.width
    h = m.top.height
    if w = 0 or h = 0 then return
    m.base.width = w : m.base.height = h
    m.img.width = w : m.img.height = h
    m.img.loadWidth = w : m.img.loadHeight = h
    m.grad.width = w : m.grad.height = h
    m.nome.width = w - 20
    m.vazio.width = w - 40
    m.vazio.translation = [20, h / 2 - 22]
    m.barraFundo.width = w
    m.barraFundo.translation = [0, h - 4]
    m.barra.translation = [0, h - 4]
    posicionarTextos()
end sub

sub posicionarTextos()
    h = m.top.height
    temSub = m.sub.text <> ""
    if temSub then
        m.sub.translation = [12, h - 26]
        base = h - 30
    else
        base = h - 12
    end if
    ' o nome cresce para cima (1 ou 2 linhas)
    ' 2 linhas só quando há espaço entre palavras para quebrar (nunca no meio da palavra)
    linhas = 1
    if m.nome.text.Len() > 16 and m.top.width < 200 and Instr(1, m.nome.text, " ") > 0 then linhas = 2
    m.nome.maxLines = linhas
    m.nome.translation = [10, base - 19 * linhas]
end sub

sub aoConteudo()
    c = m.top.itemContent
    if c = invalid then return
    card = c.card
    if card = invalid or card.DoesExist("vazio") then
        m.img.uri = ""
        m.grad.visible = false
        m.selo.visible = false
        m.nome.text = ""
        m.sub.text = ""
        m.vazio.visible = true
        m.vazio.text = tx("movies_none_card")
        m.base.color = "0xFFFFFF0D"
        m.barra.visible = false : m.barraFundo.visible = false
        return
    end if
    m.vazio.visible = false
    m.grad.visible = true
    m.base.color = "0x18262AFF"
    m.img.uri = c.HDPosterUrl
    m.nome.text = card.name
    if c.estilo = "landscape" then
        m.selo.visible = false
        if card.up_next <> invalid and card.kind <> "movie" then m.sub.text = linhaCurta(card.up_next) else m.sub.text = ""
        frac = 0
        if card.up_next <> invalid then frac = card.up_next.progress
    else
        m.sub.text = ""
        if card.kind = "movie" then
            m.selo.visible = false
        else
            m.selo.visible = true
            m.seloTxt.text = txn("n_ep", card.episode_count.toStr())
            m.seloFundo.width = m.seloTxt.boundingRect().width + 12
        end if
        frac = card.progress
    end if
    if frac > 0 then
        m.barraFundo.visible = true
        m.barra.visible = true
        m.barra.width = m.top.width * frac
    else
        m.barra.visible = false
        m.barraFundo.visible = false
    end if
    posicionarTextos()
end sub

function linhaCurta(ep as Object) as String
    t = txn("ep_n", ep.number.toStr())
    if ep.title <> invalid and ep.title <> "" then t = t + " · " + ep.title
    return t
end function
