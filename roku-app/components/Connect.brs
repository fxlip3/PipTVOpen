' Between the app and the computer: "looking for PipTV", "I did not find it" (and why), and typing the
' computer's address by hand. While it is on screen it keeps looking by itself, so turning PipTV on at the
' computer is enough to make it go away.
'
' On-screen texts come from texts.brs (Portuguese and English).

sub init()
    m.message = m.top.findNode("message")
    m.label = m.top.findNode("label")
    m.title = m.top.findNode("title")
    m.body = m.top.findNode("body")
    m.buttons = m.top.findNode("buttons")
    m.b1 = m.top.findNode("b1") : m.b1back = m.top.findNode("b1back")
    m.b2 = m.top.findNode("b2") : m.b2back = m.top.findNode("b2back")
    m.pad = m.top.findNode("pad")
    m.typedLabel = m.top.findNode("typed")
    m.padHint = m.top.findNode("padHint")
    m.again = m.top.findNode("again")

    m.label.font = fonte("Manrope-ExtraBold.ttf", 14)
    m.title.font = fonte("Sora-ExtraBold.ttf", 48)
    m.body.font = fonte("Manrope-Medium.ttf", 22)
    m.b1.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.b2.font = fonte("Manrope-ExtraBold.ttf", 17)
    m.top.findNode("padLabel").font = fonte("Manrope-ExtraBold.ttf", 14)
    m.top.findNode("padTitle").font = fonte("Sora-ExtraBold.ttf", 40)
    m.typedLabel.font = fonte("Sora-ExtraBold.ttf", 40)
    m.padHint.font = fonte("Manrope-Medium.ttf", 19)
    m.b1.text = tx("conn_again")
    m.b2.text = tx("conn_type")
    m.top.findNode("padLabel").text = tx("conn_label")
    m.top.findNode("padTitle").text = tx("pad_title")

    m.again.observeField("fire", "onTimer")
    m.state = ""            ' searching | none | network | old_app | old_pc | key
    m.twoButtons = false
    m.button = 0
    m.task = invalid
    m.typed = ""            ' what was typed in the pad, e.g. "192.168.0.10"
    m.key = [0, 0]          ' row and column of the pad's key in focus
    buildPad()
    show("searching")
end sub

' ---------------------------------------------------------------- looking

sub onActivate()
    m.top.setFocus(true)
    if m.pad.visible then return
    show("searching")
    lookFor("")
end sub

sub lookFor(typed as String)
    if m.task <> invalid then return        ' one search at a time; its answer is on the way
    m.task = CreateObject("roSGNode", "FindTask")
    m.task.typed = typed
    m.task.observeField("done", "onSearched")
    m.task.control = "RUN"
end sub

sub onSearched()
    task = m.task
    m.task = invalid
    if task = invalid then return
    if task.server <> "" then
        m.again.control = "stop"
        closePad()
        m.top.found = task.server
        return
    end if
    if task.typed <> "" then                ' the address typed by hand did not answer
        if task.reason = "old_app" or task.reason = "old_pc" or task.reason = "key" then
            closePad()
            show(task.reason)
        else
            m.padHint.text = txn("pad_no_answer", m.typed)
        end if
        return
    end if
    show(task.reason)
    m.again.control = "start"
end sub

sub onTimer()
    if not m.top.visible then
        m.again.control = "stop"
    else if not m.pad.visible then
        lookFor("")                         ' quietly: the screen only changes when the computer is found
    end if
end sub

sub show(state as String)
    texts = {
        searching: [tx("conn_label"), tx("conn_searching_title"), tx("conn_searching_body")]
        none: [tx("conn_none_label"), tx("conn_none_title"), tx("conn_none_body")]
        network: [tx("conn_network_label"), tx("conn_network_title"), tx("conn_network_body")]
        old_app: [tx("conn_update_label"), tx("conn_old_app_title"), tx("conn_old_app_body")]
        old_pc: [tx("conn_update_label"), tx("conn_old_pc_title"), tx("conn_old_pc_body")]
        key: [tx("conn_update_label"), tx("conn_key_title"), tx("conn_key_body")]
    }
    if not texts.DoesExist(state) then state = "none"
    m.state = state
    m.label.text = texts[state][0]
    m.title.text = texts[state][1]
    m.body.text = texts[state][2]
    m.twoButtons = (state = "none" or state = "old_pc")
    if not m.twoButtons then m.button = 0
    m.buttons.visible = (state <> "searching" and not m.pad.visible)
    m.b2.visible = m.twoButtons
    m.b2back.visible = m.twoButtons
    paintButtons()
end sub

sub paintButtons()
    if m.button = 0 then pintarBotao(m.b1back, m.b1, "foco") else pintarBotao(m.b1back, m.b1, "primario")
    if m.button = 1 then pintarBotao(m.b2back, m.b2, "foco") else pintarBotao(m.b2back, m.b2, "normal")
end sub

' ---------------------------------------------------------------- typing the computer's address

sub buildPad()
    holder = m.top.findNode("keys")
    rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], [".", "0", ":"]]
    m.keys = []
    for r = 0 to 3
        line = []
        for c = 0 to 2
            line.push(addKey(holder, rows[r][c], rows[r][c], c * 108, r * 84, 98, 74, 26))
        end for
        m.keys.push(line)
    end for
    m.keys.push([addKey(holder, tx("pad_erase"), "erase", 0, 346, 152, 60, 17), addKey(holder, tx("pad_connect"), "connect", 162, 346, 152, 60, 17)])
end sub

function addKey(holder as Object, text as String, value as String, x as Integer, y as Integer, w as Integer, h as Integer, size as Integer) as Object
    back = holder.createChild("Poster")
    back.uri = "pkg:/images/ret.9.png"
    back.translation = [x, y]
    back.width = w
    back.height = h
    label = holder.createChild("Label")
    label.translation = [x, y]
    label.width = w
    label.height = h
    label.horizAlign = "center"
    label.vertAlign = "center"
    label.font = fonte("Manrope-ExtraBold.ttf", size)
    label.text = text
    return { back: back, label: label, value: value }
end function

sub paintPad()
    for r = 0 to m.keys.Count() - 1
        for c = 0 to m.keys[r].Count() - 1
            k = m.keys[r][c]
            if r = m.key[0] and c = m.key[1] then
                pintarBotao(k.back, k.label, "foco")
            else if k.value = "connect" then
                pintarBotao(k.back, k.label, "primario")
            else
                pintarBotao(k.back, k.label, "normal")
            end if
        end for
    end for
    m.typedLabel.text = m.typed + "_"
end sub

sub openPad()
    if m.typed = "" then m.typed = networkPrefix()
    m.key = [0, 0]
    m.padHint.text = padHelp()
    m.message.visible = false
    m.buttons.visible = false
    m.pad.visible = true
    paintPad()
end sub

sub closePad()
    if not m.pad.visible then return
    m.pad.visible = false
    m.message.visible = true
    m.buttons.visible = (m.state <> "searching")
end sub

function padHelp() as String
    return tx("pad_help")
end function

' The beginning of the TV's own address ("192.168.0."): the computer's is almost always the same up to there.
function networkPrefix() as String
    addresses = CreateObject("roDeviceInfo").GetIPAddrs()
    for each name in addresses
        parts = addresses[name].Split(".")
        if parts.Count() = 4 then return parts[0] + "." + parts[1] + "." + parts[2] + "."
    end for
    return ""
end function

sub tap(value as String)
    if value = "connect" then
        connectTyped()
        return
    end if
    if value = "erase" then
        if Len(m.typed) > 0 then m.typed = Left(m.typed, Len(m.typed) - 1)
    else if Len(m.typed) < 21 then
        m.typed = m.typed + value
    end if
    m.padHint.text = padHelp()
    paintPad()
end sub

sub connectTyped()
    address = addressFrom(m.typed)
    if address = "" then
        m.padHint.text = tx("pad_incomplete")
    else if m.task = invalid then
        m.padHint.text = txn("pad_searching", m.typed)
        lookFor(address)
    end if
end sub

' "192.168.0.10" or "192.168.0.10:8091" -> "http://192.168.0.10:8090/"; "" when it is not an address.
function addressFrom(text as String) as String
    host = text
    port = "8090"
    colon = Instr(1, text, ":")
    if colon > 0 then
        host = Left(text, colon - 1)
        port = Mid(text, colon + 1)
        if port = "" or Instr(1, port, ":") > 0 or Instr(1, port, ".") > 0 then return ""
        if port.ToInt() < 1 or port.ToInt() > 65535 then return ""
    end if
    parts = host.Split(".")
    if parts.Count() <> 4 then return ""
    for each part in parts
        if part = "" or Len(part) > 3 then return ""
        if part.ToInt() > 255 then return ""
    end for
    return "http://" + host + ":" + port + "/"
end function

function padKey(key as String) as Boolean
    r = m.key[0]
    c = m.key[1]
    if key = "up" then
        if r > 0 then r = r - 1
    else if key = "down" then
        if r < 4 then r = r + 1
        if r = 4 and c > 1 then c = 1
    else if key = "left" then
        if c > 0 then c = c - 1
    else if key = "right" then
        last = 2
        if r = 4 then last = 1
        if c < last then c = c + 1
    else if key = "OK" then
        tap(m.keys[r][c].value)
        return true
    else if key = "back" then
        closePad()
        return true
    else if key = "replay" or LCase(key) = "backspace" then
        tap("erase")
        return true
    else if Left(key, 4) = "Lit_" then      ' typed on the keyboard of Roku's phone app
        letter = Mid(key, 5)
        if Len(letter) = 1 and Instr(1, "0123456789.:", letter) > 0 then tap(letter)
        return true
    else
        return false
    end if
    m.key = [r, c]
    paintPad()
    return true
end function

function onKeyEvent(key as String, pressed as Boolean) as Boolean
    if not pressed then return false
    if m.pad.visible then return padKey(key)
    if key = "back" then return false       ' MainScene decides: here it leaves the app
    if m.state = "searching" then return true
    if key = "left" or key = "right" then
        if m.twoButtons then
            if key = "left" then m.button = 0 else m.button = 1
            paintButtons()
        end if
    else if key = "OK" then
        if m.button = 0 then
            show("searching")
            lookFor("")
        else
            openPad()
        end if
    end if
    return true
end function
