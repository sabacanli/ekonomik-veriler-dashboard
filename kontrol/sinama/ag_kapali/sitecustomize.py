"""Sınamada ağ kapalı. kontrol/sina.py bu klasörü PYTHONPATH'e koyar; takımın ve başlattığı her Python sürecinin
yerel olmayan bağlantı denemesi hata verir VE SINAMA_AG_KAYDI dosyasına yazılır (kod hatayı yutsa bile takım kalır).
Sahtelenmemiş bir çağrı böylece internete bağlı, kararsız bir sınamaya dönüşemez."""
import os
import socket

if os.environ.get("EKORDION_SINAMA") == "1" and os.environ.get("SINAMA_AG") != "1":
    _YEREL = ("127.0.0.1", "::1", "localhost", "0.0.0.0", "")
    _connect, _connect_ex, _getaddrinfo = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def _yaz(hedef):
        yol = os.environ.get("SINAMA_AG_KAYDI")
        if yol:
            try:
                with open(yol, "a", encoding="utf-8") as f:
                    f.write(str(hedef) + "\n")
            except OSError:
                pass

    def _yerel(adres):
        if not isinstance(adres, tuple):           # AF_UNIX yolu
            return True
        return str(adres[0]) in _YEREL or str(adres[0]).startswith("127.")

    def _engel(adres):
        _yaz(f"{adres[0]}:{adres[1]}" if isinstance(adres, tuple) and len(adres) > 1 else adres)
        raise OSError(f"sınamada ağ kapalı: {adres!r} (çağrı sahtelenmemiş)")

    def connect(self, adres, *a, **k):
        if not _yerel(adres):
            _engel(adres)
        return _connect(self, adres, *a, **k)

    def connect_ex(self, adres, *a, **k):
        if not _yerel(adres):
            _engel(adres)
        return _connect_ex(self, adres, *a, **k)

    def getaddrinfo(host, *a, **k):
        if host is not None and str(host) not in _YEREL and not str(host).startswith("127."):
            _engel((host, a[0] if a else k.get("port")))
        return _getaddrinfo(host, *a, **k)

    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, getaddrinfo
