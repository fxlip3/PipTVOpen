' Player do PipTV.

sub init()
    m.video = m.top.findNode("video")
    m.carregando = m.top.findNode("carregando")
    m.pular = m.top.findNode("pular")
    m.pularFundo = m.top.findNode("pularFundo")
    m.pularTxt = m.top.findNode("pularTxt")
    m.prox = m.top.findNode("prox")
    m.proxImg = m.top.findNode("proxImg")
    m.proxNum = m.top.findNode("proxNum")
    m.proxRot = m.top.findNode("proxRot")
    m.proxTit = m.top.findNode("proxTit")
    m.audio = m.top.findNode("audio")
    m.audioLista = m.top.findNode("audioLista")
    m.contagem = m.top.findNode("contagem")
    m.salvar = m.top.findNode("salvar")

    m.carregando.font = fonte("Manrope-Bold.ttf", 20)
    m.pularTxt.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.proxNum.font = fonte("Sora-ExtraBold.ttf", 40)
    m.proxRot.font = fonte("Manrope-ExtraBold.ttf", 12)
    m.proxTit.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.top.findNode("proxDica").font = fonte("Manrope-Bold.ttf", 12)
    m.top.findNode("audioTit").font = fonte("Manrope-ExtraBold.ttf", 13)
    m.legTxt = m.top.findNode("legTxt")
    m.legTxt.font = fonte("Manrope-Medium.ttf", 15)
    m.audioLista.font = fonte("Manrope-Bold.ttf", 17)
    m.audioLista.focusedFont = fonte("Manrope-ExtraBold.ttf", 17)
    pintarBotao(m.pularFundo, m.pularTxt, "foco")
    m.carregando.text = tx("loading")
    m.pularTxt.text = tx("skip_intro")
    m.top.findNode("proxDica").text = tx("next_hint")
    m.top.findNode("audioTit").text = tx("audio_title")
    m.legTxt.text = tx("subtitle_burned")

    ' barra nativa da Roku nas cores do PipTV
    barra = m.video.trickPlayBar
    if barra <> invalid then
        barra.filledBarBlendColor = "0x19B5A8FF"
        barra.currentTimeMarkerBlendColor = "0xFFFFFFFF"
        barra.textColor = "0xE8F1F2FF"
    end if
    if m.video.bufferingBar <> invalid then m.video.bufferingBar.filledBarBlendColor = "0x19B5A8FF"
    if m.video.retrievingBar <> invalid then m.video.retrievingBar.filledBarBlendColor = "0x19B5A8FF"

    m.video.notificationInterval = 1
    m.video.observeField("position", "aoPosicao")
    m.video.observeField("state", "aoEstado")
    m.contagem.observeField("fire", "aoContagem")
    m.salvar.observeField("fire", "salvarProgresso")
    m.audioLista.observeField("itemSelected", "aoEscolherAudio")
    m.eps = []
    m.idx = -1
    m.ep = invalid
    m.legendas = []
    m.opcoes = []
    m.legendaAtual = ""
    m.legendaDecidida = true
    m.pulouAbertura = false
end sub

sub aoIniciar()
    p = m.top.iniciar
    m.pedido = p
    m.carregando.text = tx("loading")
    m.carregando.visible = true
    m.tarefa = novaApi("api/title/" + p.titulo_id, "aoCarregar")
end sub

sub aoCarregar()
    t = m.tarefa
    if m.pedido = invalid then return    ' o usuário saiu antes de a resposta chegar
    if t.erro <> "" or t.resposta = invalid then
        if t.falha = "rede" then
            sair()                  ' volta para a tela de antes...
            m.top.perdeu = true     ' ...e a cena principal põe a tela de conexão por cima, procurando sozinha
        else
            m.carregando.text = txn("video_error", t.erro)
        end if
        return
    end if
    m.titulo = t.resposta
    tp = invalid
    for each x in m.titulo.seasons
        if x.season_id = m.pedido.temp_id then tp = x
    end for
    if tp = invalid then tp = m.titulo.seasons[0]
    m.temporada = tp
    m.eps = tp.episodes
    idx = 0
    for i = 0 to m.eps.Count() - 1
        if m.eps[i].id = m.pedido.ep_id then idx = i
    end for
    tocarIdx(idx, m.pedido.doInicio = true)
end sub

sub tocarIdx(i as Integer, doInicio as Boolean)
    salvarProgresso()
    m.idx = i
    ep = m.eps[i]
    m.ep = ep
    m.op = invalid
    m.inicioCred = invalid
    for each c in ep.chapters
        if c.name = "OP" or c.name = "Opening" then m.op = c
        if (c.name = "ED" or c.name = "Ending" or c.name = "Credits") and m.inicioCred = invalid then m.inicioCred = c.start
    end for
    if m.inicioCred = invalid and ep.duration > 600 then m.inicioCred = ep.duration - 60
    m.focouPular = false
    m.pulouAbertura = false
    m.credVisto = false
    esconderProx()
    m.pular.visible = false
    m.audio.visible = false

    c = CreateObject("roSGNode", "ContentNode")
    c.url = urlDe(ep.video)
    c.streamFormat = "mp4"
    if ep.container <> invalid then
        if ep.container = "mkv" then c.streamFormat = "mkv"
    end if
    nome = m.temporada.name
    if m.temporada.kind = "movie" then c.title = nome else c.title = nome + " · " + linhaEp(ep)
    if not doInicio and ep.progress > 0 and ep.progress < 1 and ep.position > 5 then c.PlayStart = ep.position - 3
    ' legendas separadas (.srt), quando o vídeo foi convertido no modo "separada"
    m.legendas = []
    trilhas = []
    if ep.subtitles <> invalid then
        for each l in ep.subtitles
            trilhas.push({ Language: l.language, TrackName: urlDe(l.url), Description: l.name })
            preferida = false
            if l.DoesExist("preferred") then preferida = l.preferred
            m.legendas.push({ nome: l.name, idioma: l.language, trilha: urlDe(l.url), preferida: preferida })
        end for
    end if
    if trilhas.Count() > 0 then c.SubtitleTracks = trilhas
    m.legendaAtual = ""
    m.legendaDecidida = false
    m.video.globalCaptionMode = "Off"
    m.video.content = c
    m.video.control = "play"
    m.video.setFocus(true)
    m.carregando.visible = false
    m.salvar.control = "start"
end sub

function temProximo() as Boolean
    return m.idx >= 0 and m.idx < m.eps.Count() - 1
end function

sub aoPosicao()
    posi = m.video.position
    ' Pular abertura (pelos capítulos do arquivo)
    naAbertura = m.op <> invalid and posi >= m.op.start and posi < m.op.finish - 1
    ' logo depois de pular, a TV cai num quadro um pouco antes do fim da abertura: não mostrar o botão de novo
    if naAbertura and m.pulouAbertura and posi > m.op.finish - 15 then naAbertura = false
    if naAbertura and not m.pular.visible then
        m.pular.visible = true
        if not m.focouPular and not m.prox.visible then
            m.pular.setFocus(true)
            m.focouPular = true
        end if
    else if not naAbertura and m.pular.visible then
        m.pular.visible = false
        if m.pular.hasFocus() then m.video.setFocus(true)
    end if
    ' Próximo episódio nos créditos
    if temProximo() and not m.credVisto and not m.prox.visible and m.inicioCred <> invalid and posi >= m.inicioCred then
        mostrarProx()
    end if
end sub

sub mostrarProx()
    n = m.eps[m.idx + 1]
    m.proxImg.uri = urlDe(n.thumb)
    m.proxRot.text = tx("next_episode")
    m.proxTit.text = linhaEp(n)
    m.restante = 10
    m.proxNum.text = m.restante.toStr()
    m.prox.visible = true
    m.prox.setFocus(true)
    m.contagem.control = "start"
end sub

sub esconderProx()
    m.contagem.control = "stop"
    if m.prox.visible then
        m.prox.visible = false
        m.video.setFocus(true)
    end if
end sub

sub aoContagem()
    if m.video.state = "paused" then return
    m.restante = m.restante - 1
    m.proxNum.text = m.restante.toStr()
    if m.restante <= 0 then
        esconderProx()
        tocarIdx(m.idx + 1, true)
    end if
end sub

sub aoEstado()
    estado = m.video.state
    if estado = "finished" then
        salvarProgresso()
        if temProximo() and not m.credVisto then
            tocarIdx(m.idx + 1, true)
        else
            sair()
        end if
    else if estado = "error" then
        m.carregando.text = txn("video_stopped", m.video.errorMsg)
        m.carregando.visible = true
    else if estado = "paused" then
        salvarProgresso()
    else if estado = "playing" and not m.legendaDecidida then
        m.legendaDecidida = true
        ' liga a legenda no idioma do usuário só quando o áudio padrão do arquivo está em outro idioma
        ' (o servidor marca com "preferred" os áudios e as legendas nos idiomas do usuário)
        audioOk = audioPreferido()
        ligar = ""
        if m.legendas.Count() > 0 and not audioOk then
            for each l in m.legendas
                if l.preferida then
                    ligar = l.trilha
                    exit for
                end if
            end for
        end if
        ligarLegenda(ligar)
        print "PipTV áudio no idioma do usuário: "; audioOk; " | legenda: "; ligar
        print "PipTV faixas Roku: "; FormatJson(m.video.availableAudioTracks); " | atual: "; m.video.currentAudioTrack
    end if
end sub

' O áudio padrão do arquivo (informado pelo servidor) está num dos idiomas do usuário?
function audioPreferido() as Boolean
    if m.ep = invalid or m.ep.audio = invalid or m.ep.audio.Count() = 0 then return false
    escolhido = m.ep.audio[0]
    for each a in m.ep.audio
        if a.DoesExist("is_default") then
            if a.is_default then
                escolhido = a
                exit for
            end if
        end if
    end for
    if not escolhido.DoesExist("preferred") then return false
    return escolhido.preferred
end function

sub ligarLegenda(trilha as String)
    if trilha = "" then
        m.video.globalCaptionMode = "Off"
    else
        m.video.subtitleTrack = trilha
        m.video.globalCaptionMode = "On"
    end if
    m.legendaAtual = trilha
end sub

sub salvarProgresso()
    if m.ep = invalid then return
    posi = m.video.position
    if posi = invalid or posi < 1 then return
    corpo = FormatJson({ episode: m.ep.id, position: posi, duration: m.ep.duration })
    m.tarefaSalvar = novaApi("api/progress", "", "POST", corpo)
end sub

' Última gravação ao sair. As telas de trás só recarregam quando ela chega ao servidor (campo "salvo"),
' senão mostrariam o progresso de até 10 segundos atrás. Devolve true se um pedido foi enviado.
function salvarAoSair() as Boolean
    if m.ep = invalid then return false
    posi = m.video.position
    if posi = invalid or posi < 1 then return false
    corpo = FormatJson({ episode: m.ep.id, position: posi, duration: m.ep.duration })
    m.tarefaSaida = novaApi("api/progress", "aoSalvarSaida", "POST", corpo)
    return true
end function

sub aoSalvarSaida()
    m.top.salvo = true
end sub

sub sair()
    enviou = salvarAoSair()
    m.salvar.control = "stop"
    m.contagem.control = "stop"
    m.video.control = "stop"
    m.video.content = invalid
    m.ep = invalid
    m.pular.visible = false
    m.prox.visible = false
    m.audio.visible = false
    m.pedido = invalid
    m.top.fim = true
    if not enviou then m.top.salvo = true    ' nada a gravar: as telas de trás já podem atualizar
end sub

function nomeIdioma(idioma as Dynamic) as String
    if idioma = invalid or idioma = "" then return ""
    nomes = { por: tx("lang_pt"), pob: tx("lang_pt"), pt: tx("lang_pt"), eng: tx("lang_en"), en: tx("lang_en"), jpn: tx("lang_ja"),
              ja: tx("lang_ja"), spa: tx("lang_es"), es: tx("lang_es"), fre: tx("lang_fr"), fra: tx("lang_fr"), ita: tx("lang_it") }
    i = LCase(idioma)
    if nomes.DoesExist(i) then return nomes[i]
    return UCase(idioma)
end function

' Painel da tecla *: uma lista só com os áudios e as legendas (o que está em uso aparece com "(atual)").
sub abrirAudio()
    faixas = m.video.availableAudioTracks
    atual = m.video.currentAudioTrack
    print "PipTV painel: faixas="; FormatJson(faixas); " atual="; atual
    lista = CreateObject("roSGNode", "ContentNode")
    m.opcoes = []
    if faixas <> invalid then
        for each f in faixas
            nome = nomeIdioma(f.Language)
            if f.Name <> invalid and f.Name <> "" and f.Name <> f.Language then
                if nome = "" then nome = f.Name else nome = nome + " · " + f.Name
            end if
            if nome = "" then nome = txn("track_n", f.Track.toStr())
            texto = txn("audio_item", nome)
            if f.Track = atual then texto = texto + "  " + tx("current")
            lista.createChild("ContentNode").title = texto
            m.opcoes.push({ tipo: "audio", valor: f.Track })
        end for
    end if
    if m.legendas.Count() > 0 then
        texto = tx("subtitle_off")
        if m.legendaAtual = "" then texto = texto + "  " + tx("current")
        lista.createChild("ContentNode").title = texto
        m.opcoes.push({ tipo: "legenda", valor: "" })
        for each l in m.legendas
            texto = txn("subtitle_item", l.nome)
            if m.legendaAtual = l.trilha then texto = texto + "  " + tx("current")
            lista.createChild("ContentNode").title = texto
            m.opcoes.push({ tipo: "legenda", valor: l.trilha })
        end for
        m.legTxt.visible = false
    else
        m.legTxt.visible = true
    end if
    m.audioLista.content = lista
    m.audio.visible = true
    m.audioLista.setFocus(true)
end sub

sub aoEscolherAudio()
    i = m.audioLista.itemSelected
    if i >= 0 and i < m.opcoes.Count() then
        o = m.opcoes[i]
        if o.tipo = "audio" then m.video.audioTrack = o.valor else ligarLegenda(o.valor)
        print "PipTV escolheu "; o.tipo; " = "; o.valor; " | áudio atual agora: "; m.video.currentAudioTrack; " | legendas: "; m.video.globalCaptionMode
    end if
    m.audio.visible = false
    m.video.setFocus(true)
end sub

sub aoAtivar()
    if m.video.content <> invalid then m.video.setFocus(true) else m.top.setFocus(true)
end sub

function onKeyEvent(tecla as String, apertou as Boolean) as Boolean
    if not apertou then return false
    if m.audio.visible then
        if tecla = "back" or tecla = "left" or tecla = "options" then
            m.audio.visible = false
            m.video.setFocus(true)
            return true
        end if
        return false
    end if
    if m.prox.visible and m.prox.isInFocusChain() then
        if tecla = "OK" then
            esconderProx()
            tocarIdx(m.idx + 1, true)
        else if tecla = "back" then
            m.credVisto = true
            esconderProx()
        else
            m.video.setFocus(true)
        end if
        return true
    end if
    if m.pular.visible and m.pular.hasFocus() then
        if tecla = "OK" then
            m.pulouAbertura = true
            m.video.seek = m.op.finish
            m.pular.visible = false
            m.video.setFocus(true)
            return true
        else if tecla = "back" then
            sair()
            return true
        end if
        m.video.setFocus(true)
        return true
    end if
    if tecla = "back" then
        sair()
        return true
    else if tecla = "options" then
        abrirAudio()
        return true
    else if tecla = "up" and m.pular.visible then
        m.pular.setFocus(true)
        return true
    end if
    return false
end function
