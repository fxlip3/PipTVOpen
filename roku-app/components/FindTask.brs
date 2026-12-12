' Looks for the PipTV server on the home network.
'
' Three ways at once, and the first good answer wins:
'   1. the address that worked last time (kept in the Roku's registry);
'   2. the address the program wrote into the package when it installed the app (pkg:/config.json);
'   3. a shout to everybody on the network ("PIPTV?", UDP broadcast, port 8090): the computer answers on
'      which port its server is, and its address is where the answer came from.
' Whatever is heard by UDP is confirmed over HTTP, because HTTP is what the app is going to use.
'
' The TV password (pkg:/config.json "key", put there by the computer's "Update the app on the TV") goes first in
' every address: http://computer:port/k/<password>/. The address found keeps it, so every request of the app
' (pictures and videos too) carries it without anybody typing anything.

sub init()
    m.top.functionName = "findServer"
end sub

sub findServer()
    m.top.server = ""
    m.top.reason = "none"
    if not hasNetwork() then
        print "PipTV search: the TV has no network"
        m.top.reason = "network"
        m.top.done = true
        return
    end if

    port = CreateObject("roMessagePort")
    m.key = packageValue("key")
    m.asked = {}        ' request id -> the address it is trying
    m.requests = []     ' a request that is let go of is cancelled: keep them until the end
    udp = invalid
    limit = 3600
    if m.top.typed <> "" then
        probe(m.top.typed, port)
        limit = 5000
    else
        probe(savedAddress(), port)
        probe(packageAddress(), port)
        udp = startShouting(port)
    end if

    clock = CreateObject("roTimespan")
    clock.Mark()
    lastShout = -1000   ' the first shout goes out right away
    found = ""
    while found = "" and clock.TotalMilliseconds() < limit
        msg = wait(250, port)
        if type(msg) = "roUrlEvent" then
            found = goodAnswer(msg)
        else if type(msg) = "roSocketEvent" and udp <> invalid then
            probe(heardFrom(udp), port)
        end if
        if udp <> invalid and clock.TotalMilliseconds() - lastShout > 900 then
            shout(udp)          ' packets get lost on Wi-Fi: say it again
            lastShout = clock.TotalMilliseconds()
        end if
    end while

    for each request in m.requests
        request.AsyncCancel()
    end for
    if udp <> invalid then udp.close()
    if found <> "" then
        remember(found)
        m.top.server = found
    end if
    print "PipTV search: found '"; found; "' in "; clock.TotalMilliseconds(); " ms (reason: "; m.top.reason; ")"
    m.top.done = true
end sub

function hasNetwork() as Boolean
    info = CreateObject("roDeviceInfo")
    if not info.GetLinkStatus() then return false
    return info.GetIPAddrs().Count() > 0
end function

' ---------------------------------------------------------------- asking an address over HTTP

sub probe(typed as String, port as Object)
    address = withKey(typed)
    if address = "" or m.asked.DoesExist(address) then return
    request = CreateObject("roUrlTransfer")
    request.SetMessagePort(port)
    request.RetainBodyOnError(true)     ' a "wrong password" answer still says it came from a PipTV
    request.SetUrl(address + "api")
    request.AddHeader("X-PipTV-App", CreateObject("roAppInfo").GetVersion())
    if request.AsyncGetToString() then
        print "PipTV search: asking "; address
        m.asked[address] = true
        m.asked[request.GetIdentity().toStr()] = address
        m.requests.push(request)
    end if
end sub

' The address when the answer is a PipTV this app can talk to; "" otherwise (and the reason, when there is one).
function goodAnswer(msg as Object) as String
    id = msg.GetSourceIdentity().toStr()
    if not m.asked.DoesExist(id) then return ""
    data = ParseJson(msg.GetString())
    if type(data) <> "roAssociativeArray" then return ""
    if not data.DoesExist("piptv") then return ""
    if msg.GetResponseCode() = 403 then
        ' a PipTV, but the password is not its own: this app was installed by another computer
        if data.DoesExist("error") then
            if GetInterface(data.error, "ifString") <> invalid then
                if data.error = "key" then m.top.reason = "key"
            end if
        end if
        return ""
    end if
    if msg.GetResponseCode() <> 200 then return ""
    level = 0
    if data.DoesExist("api") then
        if GetInterface(data.api, "ifInt") <> invalid then level = data.api
    end if
    if level < 2 then
        m.top.reason = "old_pc"         ' a PipTV on the computer from before this app (level 2: the password)
        return ""
    else if level > 2 then
        m.top.reason = "old_app"        ' the computer's PipTV is newer than this app understands
        return ""
    end if
    sent = false                        ' did the password reach it? (not when the package has none)
    if data.DoesExist("key") then
        if GetInterface(data.key, "ifBoolean") <> invalid then sent = data.key
    end if
    if not sent then
        m.top.reason = "key"
        return ""
    end if
    return m.asked[id]
end function

' ---------------------------------------------------------------- shouting on the network (UDP)

function startShouting(port as Object) as Object
    udp = CreateObject("roDatagramSocket")
    if udp = invalid then return invalid
    udp.setMessagePort(port)
    udp.setBroadcast(true)
    udp.notifyReadable(true)
    return udp
end function

sub shout(udp as Object)
    ' to "everybody", and to "everybody of this network" (some routers only pass one of the two)
    targets = ["255.255.255.255"]
    addresses = CreateObject("roDeviceInfo").GetIPAddrs()
    for each name in addresses
        parts = addresses[name].Split(".")
        if parts.Count() = 4 then targets.push(parts[0] + "." + parts[1] + "." + parts[2] + ".255")
    end for
    for each target in targets
        destination = CreateObject("roSocketAddress")
        destination.setAddress(target + ":8090")
        udp.setSendToAddress(destination)
        udp.sendStr("PIPTV?")
    end for
end sub

' The address of the server that answered the shout, or "".
function heardFrom(udp as Object) as String
    if not udp.isReadable() then return ""
    text = udp.receiveStr(512)
    sender = udp.getReceivedFromAddress()
    if text = "" or sender = invalid then return ""
    data = ParseJson(text)
    if type(data) <> "roAssociativeArray" then return ""
    if not data.DoesExist("piptv") or not data.DoesExist("port") then return ""
    if GetInterface(data.port, "ifInt") = invalid then return ""
    print "PipTV search: a computer answered the shout: "; sender.getHostName()
    return "http://" + sender.getHostName() + ":" + data.port.toStr() + "/"
end function

' ---------------------------------------------------------------- what the app already knows

function savedAddress() as String
    section = CreateObject("roRegistrySection", "PipTV")
    if section.Exists("server") then return section.Read("server")
    return ""
end function

sub remember(address as String)
    section = CreateObject("roRegistrySection", "PipTV")
    if section.Exists("server") then
        if section.Read("server") = address then return
    end if
    section.Write("server", address)
    section.Flush()
end sub

function packageAddress() as String
    return packageValue("server")
end function

' A text the computer wrote into pkg:/config.json when it installed the app ("server", "key"), or "".
function packageValue(name as String) as String
    text = ReadAsciiFile("pkg:/config.json")
    if text = "" then return ""
    data = ParseJson(text)
    if type(data) <> "roAssociativeArray" then return ""
    if not data.DoesExist(name) then return ""
    if GetInterface(data[name], "ifString") = invalid then return ""
    return data[name]
end function

' http://computer:port/ -> http://computer:port/k/<password>/ (an address saved before keeps only its start).
function withKey(address as String) as String
    if address = "" then return ""
    cut = Instr(1, address, "/k/")       ' 1 = the first letter; 0 = not there
    if cut > 0 then address = Left(address, cut)
    if Right(address, 1) <> "/" then address = address + "/"
    if m.key = "" then return address
    return address + "k/" + m.key + "/"
end function
