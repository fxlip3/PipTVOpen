' PipTV: navegação entre as telas.

sub init()
    ' O endereço do computador não fica mais no app: a tela de conexão (Connect) acha o PipTV na rede.
    m.global.addFields({ servidor: "" })
    m.top.backgroundColor = "0x0A1012FF"
    m.top.backgroundUri = ""
    m.telas = {
        conexao: m.top.findNode("conexao")
        inicio: m.top.findNode("inicio")
        serie: m.top.findNode("serie")
        player: m.top.findNode("player")
    }
    m.telas.conexao.observeField("found", "aoEncontrar")
    m.telas.inicio.observeField("acao", "aoAcao")
    m.telas.serie.observeField("acao", "aoAcao")
    m.telas.player.observeField("fim", "aoFimPlayer")
    m.telas.player.observeField("salvo", "aoProgressoSalvo")
    m.telas.player.observeField("perdeu", "semServidor")
    ' De tempos em tempos pergunta ao computador se ele continua lá: se o PipTV for desligado, a tela de conexão
    ' aparece sozinha, sem a pessoa precisar apertar nada.
    m.pulso = m.top.findNode("pulso")
    m.pulso.observeField("fire", "aoPulso")
    m.batida = invalid
    m.semResposta = 0
    m.pilha = []
    m.atual = "conexao"
    m.depois = "inicio"     ' a tela que volta quando o computador for encontrado
    m.conectou = false
    mostrar("conexao")
end sub

' O computador foi encontrado (na abertura, ou de novo depois de sumir).
sub aoEncontrar()
    m.global.servidor = m.telas.conexao.found
    destino = m.depois
    if destino = "" then destino = "inicio"
    m.depois = ""
    mostrar(destino)
    if m.conectou then      ' as telas de trás ficaram com o que tinham antes de o computador sumir
        m.telas.inicio.recarregar = true
        if destino = "serie" then m.telas.serie.recarregar = true
    end if
    m.conectou = true
    m.semResposta = 0
    m.pulso.control = "start"
end sub

sub aoPulso()
    if m.atual <> "inicio" and m.atual <> "serie" then return   ' o player tem os avisos dele
    if m.batida <> invalid then return
    m.batida = CreateObject("roSGNode", "ApiTask")
    m.batida.url = m.global.servidor + "api"
    m.batida.espera = 3000
    m.batida.observeField("pronto", "aoBatida")
    m.batida.control = "RUN"
end sub

sub aoBatida()
    t = m.batida
    m.batida = invalid
    if t = invalid then return
    if t.falha = "rede" then
        m.semResposta = m.semResposta + 1
        if m.semResposta >= 2 then semServidor()    ' duas seguidas: uma só pode ser um soluço do Wi-Fi
    else
        m.semResposta = 0
    end if
end sub

' Uma tela pediu algo e o computador não respondeu: volta para a tela de conexão, que procura sozinha.
sub semServidor()
    ' (uma resposta atrasada de outra tela não tira o player da frente: ele tem os avisos dele)
    if m.atual = "conexao" or m.atual = "player" then return
    m.pulso.control = "stop"
    m.depois = m.atual
    mostrar("conexao")
end sub

sub mostrar(nome as String)
    for each k in m.telas
        m.telas[k].visible = (k = nome)
    end for
    m.atual = nome
    m.telas[nome].ativar = true
end sub

sub ir(nome as String)
    m.pilha.push(m.atual)
    mostrar(nome)
end sub

function voltar() as Boolean
    if m.pilha.Count() = 0 then return false
    mostrar(m.pilha.Pop())
    return true
end function

sub aoAcao(evento as Object)
    a = evento.getData()
    if a.acao = "serie" then
        m.telas.serie.abrir = a
        ir("serie")
    else if a.acao = "tocar" then
        m.telas.player.iniciar = a
        ir("player")
    else if a.acao = "semServidor" then
        semServidor()
    end if
end sub

sub aoFimPlayer()
    voltar()
end sub

' O progresso da última sessão já chegou ao servidor: atualiza as telas de trás.
sub aoProgressoSalvo()
    m.telas.inicio.recarregar = true
    if m.atual = "serie" then m.telas.serie.recarregar = true
end sub

function onKeyEvent(tecla as String, apertou as Boolean) as Boolean
    if not apertou then return false
    if m.atual = "conexao" then return false    ' sem computador não há para onde voltar: Voltar sai do app
    if tecla = "back" then return voltar()
    return false
end function
