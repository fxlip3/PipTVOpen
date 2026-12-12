sub init()
    m.img = m.top.findNode("img")
    m.num = m.top.findNode("num")
    m.numFundo = m.top.findNode("numFundo")
    m.visto = m.top.findNode("visto")
    m.barra = m.top.findNode("barra")
    m.barraFundo = m.top.findNode("barraFundo")
    m.anel = m.top.findNode("anel")
    m.titulo = m.top.findNode("titulo")
    m.detalhe = m.top.findNode("detalhe")
    m.num.font = criarFonte("Manrope-ExtraBold.ttf", 12)
    m.titulo.font = criarFonte("Manrope-ExtraBold.ttf", 16)
    m.detalhe.font = criarFonte("Manrope-Bold.ttf", 13)
end sub

function criarFonte(arquivo as String, tamanho as Integer) as Object
    f = CreateObject("roSGNode", "Font")
    f.uri = "pkg:/fonts/" + arquivo
    f.size = tamanho
    return f
end function

sub aoConteudo()
    c = m.top.itemContent
    if c = invalid then return
    ep = c.ep
    m.img.uri = c.HDPosterUrl
    m.num.text = txn("ep_n", ep.number.toStr())
    m.numFundo.width = m.num.boundingRect().width + 12
    m.num.visible = (c.filme <> true)          ' a film has no "Ep. 1"
    m.numFundo.visible = m.num.visible
    if ep.title <> invalid and ep.title <> "" then m.titulo.text = ep.title else m.titulo.text = txn("episode_n", ep.number.toStr())
    dur = Int(ep.duration / 60 + 0.5)
    detalhe = dur.toStr() + " min"
    m.visto.visible = ep.progress >= 1
    if ep.progress >= 1 then
        detalhe = detalhe + " · " + tx("watched")
    else if ep.progress > 0 then
        detalhe = detalhe + " · " + txn("left_n", Int(ep.duration * (1 - ep.progress) / 60 + 0.5).toStr() + " min")
    end if
    m.detalhe.text = detalhe
    m.barraFundo.visible = ep.progress > 0
    m.barra.visible = ep.progress > 0
    m.barra.width = 266 * ep.progress
end sub

sub aoFoco()
    if m.top.rowListHasFocus then m.anel.opacity = m.top.focusPercent else m.anel.opacity = 0
end sub
