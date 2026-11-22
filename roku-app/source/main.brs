' PipTV - ponto de entrada do app na Roku.
sub Main(args as Dynamic)
    tela = CreateObject("roSGScreen")
    porta = CreateObject("roMessagePort")
    tela.setMessagePort(porta)
    cena = tela.CreateScene("MainScene")
    tela.show()
    while true
        msg = wait(0, porta)
        if type(msg) = "roSGScreenEvent" and msg.isScreenClosed() then return
    end while
end sub
