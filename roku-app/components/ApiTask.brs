sub init()
    m.top.functionName = "executar"
end sub

sub executar()
    t = CreateObject("roUrlTransfer")
    porta = CreateObject("roMessagePort")
    t.SetMessagePort(porta)
    t.SetUrl(m.top.url)
    t.AddHeader("Content-Type", "application/json")
    t.AddHeader("X-PipTV-App", CreateObject("roAppInfo").GetVersion())
    if m.top.metodo = "POST" then
        t.AsyncPostFromString(m.top.corpo)
    else
        t.AsyncGetToString()
    end if
    msg = wait(m.top.espera, porta)
    if type(msg) = "roUrlEvent" then
        codigo = msg.GetResponseCode()
        if codigo = 200 then
            dados = ParseJson(msg.GetString())
            if dados <> invalid then
                m.top.resposta = dados
            else
                m.top.falha = "servidor"
                m.top.erro = "bad JSON"
            end if
        else if codigo < 0 then
            m.top.falha = "rede"        ' nem chegou a falar com o PC
            m.top.erro = msg.GetFailureReason()
        else
            m.top.falha = "servidor"
            m.top.erro = "HTTP " + codigo.toStr()
        end if
    else
        t.AsyncCancel()
        m.top.falha = "rede"
        m.top.erro = "timeout"
    end if
    m.top.pronto = true
end sub
