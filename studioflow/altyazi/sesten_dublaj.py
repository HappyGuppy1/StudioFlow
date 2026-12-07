"""Sesten dublaja: ses/video dosyasını yazıya dök, dolguları kes, dublajı **aynı sürede** kur.

Akış:

1. **Döküm** — `sesten_yazi.yaziya_dok` zamanlı kipte çalışır: her kelimenin zamanı
   alınır, "eee", "ııı", "hmm" gibi dolgular kelime listesinden atılır ve **nerede
   oldukları** (`dolgular`) saklanır.
2. **Bloklar** — kelimeler bloklara ayrılır. Yeni blok üç yerde başlar: cümle sonu,
   atılan bir dolgunun bıraktığı boşluk (`DOLGU_BOSLUGU`) ve uzun bir duraklama
   (`DURAKLAMA`). Her blok orijinal konuşmanın başladığı anda başlar; dolgunun
   yeri bloklar arasında kaldığı için dublajda **sessizlik** olarak kalır.
3. **Dublaj** — mevcut sahneli dublaj altyapısı kullanılır (`diller._sahneli_dublaj`):
   bloklar tek istekte, pencerelerine sığacak kelime bütçesiyle çevrilir (kaynak ve
   hedef dil aynıysa çeviri yapılmaz, metin yeniden seslendirilir), büyük parçalar
   hâlinde okunur, blok sınırlarından kesilir, pencerelerine yerleştirilir; uzun
   kalan blok en fazla 1,12× hızlanır, sesler üst üste binmez.
4. **Süre** — çıktı WAV'ı kaynağın süresine **örneğine kadar** eşitlenir
   (`sahne_dublaji.sureye_esitle`) ve sonuçta iki süre yan yana yazılır. Kaynak bir
   videoysa ses değiştirilmiş bir MP4 de yazılır (görüntü yeniden kodlanmaz).
"""
import shutil
from pathlib import Path

import soundfile as sf

from studioflow.altyazi import sesten_yazi
from studioflow.cekirdek.diller import LANGUAGES
from studioflow.cekirdek.ffmpeg import VARSAYILAN as FFMPEG
from studioflow.proje.sabitler import VARSAYILAN_STIL

# Atılan dolgunun bıraktığı boşluk en az bu kadarsa (sn) orada blok bölünür ve dublajda
# o an sessiz kalır. Daha kısa dolgular bir nefes kadardır; bölmek tonlamayı bozar.
DOLGU_BOSLUGU = 0.25
# Dolgudan önce biten bloğun en fazla bu kadar (sn) uzamasına izin verilir; ötesi hızlanır.
DOLGU_PAYI = 0.15
# Dolgu olmasa da bu kadar süren duraklama (sn) yeni blok başlatır.
DURAKLAMA = 0.7
# Hiç duraklamasız uzun konuşmada blok bu kadar kelimeyi geçerse en uzun aradan bölünür.
AZAMI_KELIME = 40


class SestenDublajHatasi(RuntimeError):
    """Kullanıcıya gösterilecek, anlaşılır hata."""


def _cumle_sonu(kelime):
    return bool(sesten_yazi._CUMLE_SONU.search(kelime))


def _arada_dolgu(onceki_son, sonraki_bas, dolgular):
    """`[onceki_son, sonraki_bas]` boşluğunda atılmış bir dolgu var mı?"""
    return any(onceki_son - 0.05 <= (bas + son) / 2 <= sonraki_bas + 0.05 for bas, son in dolgular)


def _uzun_blogu_bol(kelimeler):
    """`AZAMI_KELIME`'yi aşan kelime grubunu en uzun aralardan böl."""
    if len(kelimeler) <= AZAMI_KELIME:
        return [kelimeler]
    alt, ust = len(kelimeler) // 4, len(kelimeler) - len(kelimeler) // 4
    k = max(range(max(1, alt), max(alt + 1, ust)),
            key=lambda i: kelimeler[i][0] - kelimeler[i - 1][1])
    return _uzun_blogu_bol(kelimeler[:k]) + _uzun_blogu_bol(kelimeler[k:])


def bloklari_kur(kelimeler, dolgular=(), dolgu_boslugu=DOLGU_BOSLUGU, duraklama=DURAKLAMA):
    """Zamanlı kelimelerden dublaj blokları `[{"text", "bas", "son"}]`.

    Blok cümle sonunda, atılan dolgunun yerinde (boşluk ≥ `dolgu_boslugu`) ya da uzun
    duraklamada (≥ `duraklama`) biter. Bloğun zamanı ilk kelimenin başı → son
    kelimenin sonudur; aradaki boşluklar dublajda sessiz kalır.
    """
    gruplar, acik, dolgulu = [], [], set()
    for kelime in kelimeler:
        if acik:
            onceki = acik[-1]
            bosluk = kelime[0] - onceki[1]
            dolgu = bosluk >= dolgu_boslugu and _arada_dolgu(onceki[1], kelime[0], dolgular)
            if _cumle_sonu(onceki[2]) or bosluk >= duraklama or dolgu:
                if dolgu:
                    dolgulu.add(len(gruplar))
                gruplar.append(acik)
                acik = []
        acik.append(kelime)
    if acik:
        gruplar.append(acik)
    bloklar = []
    for sira, grup in enumerate(gruplar):
        parcalar = _uzun_blogu_bol(grup)
        for alt, parca in enumerate(parcalar):
            metin = " ".join(" ".join(k[2] for k in parca).split())
            if not metin:
                continue
            blok = {"text": metin, "bas": float(parca[0][0]),
                    "son": float(max(parca[-1][1], parca[0][0]))}
            if sira in dolgulu and alt == len(parcalar) - 1:
                # Arkasında kesilmiş bir dolgu var: blok o boşluğa taşmasın, orası sessiz kalsın.
                blok["bitis"] = blok["son"] + DOLGU_PAYI
            bloklar.append(blok)
    return bloklar


def _video_var_mi(kaynak):
    return bool(FFMPEG.probe(["-select_streams", "v", "-show_entries", "stream=codec_type",
                              "-of", "csv=p=0"], kaynak).strip())


def videoya_ekle(kaynak, ses, hedef, sure):
    """Kaynağın görüntüsünü dublaj sesiyle birleştir; görüntü kopyalanır, kodlanmaz.

    Kapsayıcı MP4'e uymayan görüntülerde (ör. VP9) H.264'e kodlanır. Süre `-t` ile
    kaynağınkine sabitlenir.
    """
    ffmpeg = FFMPEG.ffmpeg()
    temel = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(kaynak),
             "-i", str(ses), "-map", "0:v:0", "-map", "1:a:0"]
    son = ["-c:a", "aac", "-b:a", "192k", "-t", f"{sure:.3f}", "-movflags", "+faststart",
           str(hedef)]
    ok, hata = FFMPEG.calistir(temel + ["-c:v", "copy"] + son)
    if not ok:
        ok, hata = FFMPEG.calistir(temel + ["-c:v", "libx264", "-preset", "veryfast",
                                            "-crf", "20", "-pix_fmt", "yuv420p"] + son)
    if not ok or not Path(hedef).is_file():
        raise SestenDublajHatasi("Dublajlı video yazılamadı: " + hata)
    return Path(hedef)


def sure_metni(saniye):
    dakika, kalan = divmod(max(0.0, saniye), 60)
    return f"{int(dakika):02d}:{kalan:06.3f}"


def sesten_dublaj(kaynak, cikti_klasoru, kaynak_dil, hedef_dil, provider, edge_ses="",
                  gemini_model="", gemini_ses="Charon", hiz=0, ton=0, ceviri_ai="gemini",
                  stil="", video_yaz=True):
    """Üreteç: ilerleme satırları verir; sonunda sonuç sözlüğünü döndürür.

    Dönüş: `{"ses", "dosyalar", "metin", "notlar", "sure", "cikti_sure", "blok", "dolgu"}`.
    """
    from studioflow.proje.katmanlar import diller   # proje paketi ağır; yalnız burada

    kaynak = Path(kaynak)
    if kaynak_dil not in LANGUAGES or kaynak_dil == "auto":
        raise SestenDublajHatasi("Konuşmanın dilini seç (otomatik algılama dublajda kullanılmaz).")
    if hedef_dil not in LANGUAGES or hedef_dil == "auto":
        raise SestenDublajHatasi("Geçerli bir dublaj dili seç.")
    cikti = Path(cikti_klasoru)
    cikti.mkdir(parents=True, exist_ok=True)

    # 1) Döküm: kelime zamanları + atılan dolguların yerleri.
    akis = sesten_yazi.yaziya_dok(kaynak, cikti / "dokum", kaynak_dil, True, ())
    try:
        while True:
            yield next(akis)
    except StopIteration as bitis:
        dokum = bitis.value
    except sesten_yazi.SestenYaziHatasi as exc:
        raise SestenDublajHatasi(str(exc)) from exc
    kelimeler, dolgular, toplam = dokum["kelimeler"], dokum["dolgular"], float(dokum["sure"])
    if not kelimeler:
        raise SestenDublajHatasi("Dosyada konuşma bulunamadı (döküm boş).")

    # 2) Bloklar: cümle sonu · dolgu yeri · uzun duraklama.
    bloklar = bloklari_kur(kelimeler, dolgular)
    yield (f"Döküm tamam: {len(kelimeler)} kelime, {len(dolgular)} dolgu kesildi; "
           f"{len(bloklar)} dublaj bloğu orijinal zamanlara oturtuluyor…")

    # 3) Dublaj: projesiz bir `veri` ile sahneli dublaj altyapısı.
    veri = {"ayarlar": {"ses": {"stil": stil or VARSAYILAN_STIL, "dil": kaynak_dil},
                        "video": {"ai": ceviri_ai or "gemini", "model": ""},
                        "altyazi": {"acik": True, "ayar": None}},
            "ses": {"sure": toplam}, "adimlar": []}
    calisma = cikti / ".calisma"
    try:
        sonuc = yield from diller._sahneli_dublaj(
            veri, None, hedef_dil, hedef_dil, True, provider, edge_ses, gemini_model,
            gemini_ses, hiz, ton, ceviri_ai, bloklar=bloklar, calisma_kok=calisma,
            paket=lambda mesaj: mesaj, tam_sure=True)
        if sonuc is None:
            raise SestenDublajHatasi("Dublaj tamamlanamadı; ayrıntı yukarıdaki satırda.")
        ses, altyazilar, metin, notlar = sonuc

        ad = f"{kaynak.stem}-dublaj-{hedef_dil}"
        ses_yolu = Path(shutil.copyfile(ses, cikti / f"{ad}.wav"))
        dosyalar = [ses_yolu]
        for yol in altyazilar:
            dosyalar.append(Path(shutil.copyfile(yol, cikti / f"{ad}{Path(yol).suffix}")))
        metin_yolu = cikti / f"{ad}.txt"
        metin_yolu.write_text(metin + "\n", encoding="utf-8")
        dosyalar.append(metin_yolu)
    finally:
        shutil.rmtree(calisma, ignore_errors=True)

    # 4) Süre denetimi: örnek sayısı kaynağın süresiyle aynı olmalı.
    bilgi = sf.info(str(ses_yolu))
    cikti_sure = bilgi.frames / bilgi.samplerate
    if abs(cikti_sure - toplam) > 1.0 / bilgi.samplerate + 1e-6:
        raise SestenDublajHatasi(f"Süre tutmadı: kaynak {sure_metni(toplam)}, "
                                 f"dublaj {sure_metni(cikti_sure)}.")

    if video_yaz and _video_var_mi(kaynak):
        yield "Dublaj sesi videoya ekleniyor (görüntü kopyalanır)…"
        try:
            dosyalar.insert(0, videoya_ekle(kaynak, ses_yolu, cikti / f"{ad}.mp4", toplam))
        except SestenDublajHatasi as exc:
            notlar.append(str(exc))
    notlar.insert(0, f"{len(dolgular)} dolgu ('eee', 'ııı' vb.) kesildi, yerleri sessiz")
    return {"ses": ses_yolu, "dosyalar": dosyalar + list(dokum["dosyalar"]), "metin": metin,
            "notlar": notlar, "sure": toplam, "cikti_sure": cikti_sure,
            "blok": len(bloklar), "dolgu": len(dolgular)}
