"""Araçlar › Sesten dublaja — geri çağrılar.

Akış `altyazi.sesten_dublaj` modülündedir: döküm → dolgu kesme → blok blok dublaj →
kaynakla birebir aynı süre. Büyük videolar tarayıcıdan yüklenemediği için (20 MB)
bilgisayardaki dosyanın yolu da verilebilir.
"""
from studioflow.altyazi import sesten_dublaj, sesten_yazi
from studioflow.arayuz.islevler_yazi_araci import _kaynak
from studioflow.cekirdek import depolama
from studioflow.cekirdek.metin import ilk_satir as _ilk_satir

SD_HAZIR = ("Hazır. Ses ya da video dosyanı yükle (20 MB'a kadar) veya bilgisayardaki yolunu "
            "yapıştır; konuşma dilini, dublaj dilini ve sesi seç, sonra **Dublajı oluştur**'a "
            "bas. Döküm için Gemini, blok sınırları için Cloudflare (whisper) hesapları "
            "**API hesapları** sekmesindedir.")


def sesten_dublaj_uret(dosya, yol, kaynak_dil, hedef_dil, provider, edge_ses, gemini_model,
                       gemini_ses, hiz, ton, ceviri_ai, video_yaz):
    """Çıkışlar: (durum, dinleme sesi, metin, indirilecek dosyalar)."""
    kaynak = _kaynak(dosya, yol)
    if kaynak is None:
        yield "Önce bir dosya yükle ya da bilgisayardaki dosyanın yolunu yaz.", None, "", None
        return
    hedef = sesten_yazi.cikti_klasoru(depolama.VARSAYILAN.hedef_klasoru("dublaj"), kaynak)
    satirlar = []
    akis = sesten_dublaj.sesten_dublaj(kaynak, hedef, kaynak_dil, hedef_dil, provider,
                                       edge_ses, gemini_model, gemini_ses, hiz, ton,
                                       ceviri_ai, video_yaz=bool(video_yaz))
    try:
        while True:
            satir = next(akis)
            if not satirlar or satirlar[-1] != satir:
                satirlar.append(satir)
            yield "\n".join(satirlar[-8:]), None, "", None
    except StopIteration as bitis:
        sonuc = bitis.value
    except sesten_dublaj.SestenDublajHatasi as exc:
        yield "\n".join(satirlar[-6:] + [f"❌ {exc}"]), None, "", None
        return
    except Exception as exc:
        yield "\n".join(satirlar[-6:] + [f"❌ Beklenmeyen hata: {_ilk_satir(exc, 300)}"]), None, "", None
        return
    ozet = (f"✅ Tamam · {sonuc['blok']} blok · {sonuc['dolgu']} dolgu kesildi\n"
            f"Süre: kaynak {sesten_dublaj.sure_metni(sonuc['sure'])} · "
            f"dublaj {sesten_dublaj.sure_metni(sonuc['cikti_sure'])} (birebir)\n"
            + "".join(f"· {n}\n" for n in sonuc["notlar"])
            + f"Kaydedildi: {hedef}")
    yield ozet, str(sonuc["ses"]), sonuc["metin"], [str(y) for y in sonuc["dosyalar"]]
