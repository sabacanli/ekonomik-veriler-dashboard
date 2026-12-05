"""Sınama koşucusu: guncelle.py'yi ağa çıkmadan çalıştırır.
Kullanım: alim_kos.py <betik> <html dosyası | -> <http kodu> <sahte bugün GG.AA.YYYY | -> [betik argümanları…]"""
import runpy
import sys
import types

betik, html, kod, bugun = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
ek = sys.argv[5:]

import requests      # noqa: E402


class _Yanit:
    def __init__(self, metin, kod):
        self.text, self.status_code, self.encoding = metin, kod, "utf-8"


metin = "" if html == "-" else open(html, encoding="utf-8").read()
requests.get = lambda *a, **k: _Yanit(metin, kod)

if bugun != "-":
    import datetime as gercek

    g, a, y = (int(x) for x in bugun.split("."))

    class _Meta(type):
        def __instancecheck__(cls, nesne):
            return isinstance(nesne, gercek.datetime)

    class SahteDT(gercek.datetime, metaclass=_Meta):
        @classmethod
        def now(cls, tz=None):
            return cls(y, a, g, 9, 0, 0)

    sahte = types.ModuleType("datetime")
    sahte.__dict__.update(gercek.__dict__)
    sahte.datetime = SahteDT
    sys.modules["datetime"] = sahte

sys.argv = [betik] + ek
runpy.run_path(betik, run_name="__main__")
