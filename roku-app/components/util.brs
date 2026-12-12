' Funções comuns às telas do PipTV. Os textos vêm de texts.brs (tx, txn): quem inclui este arquivo inclui aquele.

function novaApi(caminho as String, callback as String, metodo = "GET" as String, corpo = "" as String) as Object
    t = CreateObject("roSGNode", "ApiTask")
    t.url = m.global.servidor + caminho
    t.metodo = metodo
    t.corpo = corpo
    if callback <> "" then t.observeField("pronto", callback)
    t.control = "RUN"
    return t
end function

function urlDe(caminho as Dynamic) as String
    if caminho = invalid or caminho = "" then return ""
    return m.global.servidor + caminho
end function

function fonte(arquivo as String, tamanho as Integer) as Object
    f = CreateObject("roSGNode", "Font")
    f.uri = "pkg:/fonts/" + arquivo
    f.size = tamanho
    return f
end function

function fmtMin(seg as Dynamic) as String
    if seg = invalid then return ""
    mins = Int(seg / 60 + 0.5)
    if mins < 1 then mins = 1
    if mins >= 60 then return (mins \ 60).toStr() + " h " + (mins mod 60).toStr() + " min"
    return mins.toStr() + " min"
end function

function rotEp(ep as Object) as String
    return txn("ep_n", ep.number.toStr())
end function

function linhaEp(ep as Object) as String
    if ep.title <> invalid and ep.title <> "" then return rotEp(ep) + " · " + ep.title
    return rotEp(ep)
end function

function tituloEp(ep as Object) as String
    if ep.title <> invalid and ep.title <> "" then return ep.title
    return txn("episode_n", ep.number.toStr())
end function

function metaCard(c as Object) as String
    partes = []
    if c.year <> invalid then partes.push(c.year.toStr())
    if c.episode_count <> invalid then
        if c.kind = "movie" then
            partes.push(tx("movie"))
        else if c.episode_count = 1 then
            partes.push(tx("one_episode"))
        else
            partes.push(txn("n_episodes", c.episode_count.toStr()))
        end if
    end if
    if c.genres <> invalid and c.genres <> "" then partes.push(c.genres)
    texto = ""
    for each p in partes
        if texto <> "" then texto = texto + "   ·   "
        texto = texto + p
    end for
    return texto
end function

function extraCard(c as Object) as String
    p = c.up_next
    if p = invalid then return ""
    if p.progress > 0 and p.progress < 1 then
        faltam = txn("left_n", fmtMin(p.duration * (1 - p.progress)))
        if c.kind = "movie" then return tx("continue") + " · " + faltam
        return txn("continue_item", linhaEp(p)) + " · " + faltam
    end if
    if c.progress > 0 and c.kind <> "movie" then return txn("next_item", linhaEp(p))
    return ""
end function

' Botão desenhado com o 9-patch branco: estilo "foco" (branco), "primario" (petróleo) ou "normal" (translúcido).
sub pintarBotao(fundo as Object, texto as Object, estilo as String)
    if estilo = "foco" then
        fundo.blendColor = "0xFFFFFFFF"
        fundo.opacity = 1
        texto.color = "0x061012FF"
    else if estilo = "primario" then
        fundo.blendColor = "0x0E7F78FF"
        fundo.opacity = 1
        texto.color = "0xFFFFFFFF"
    else
        fundo.blendColor = "0xE8F1F2FF"
        fundo.opacity = 0.14
        texto.color = "0xE8F1F2FF"
    end if
end sub
