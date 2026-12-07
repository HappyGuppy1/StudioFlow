"""Araçlar › Sesten dublaja sekmesi (projeden bağımsız)."""
import gradio as gr

from studioflow.arayuz import tema
from studioflow.arayuz.islevler_dublaj_araci import SD_HAZIR, sesten_dublaj_uret
from studioflow.arayuz.islevler_proje import pj_dil_degisti
from studioflow.arayuz.islevler_ses import ilk_ses
from studioflow.arayuz.sayfa import Sayfa
from studioflow.cekirdek.diller import LANGUAGES
from studioflow.saglayicilar import metin_ortak, ses_edge
from studioflow.saglayicilar.ses_ortak import GEMINI_MODELS, VOICES

_DILLER = [(ad, kod) for kod, ad in LANGUAGES.items() if kod != "auto"]


class DublajAraciSayfasi(Sayfa):
    ad = "dublaj"

    def kur(self, b):
        with gr.Tab("Sesten dublaja", elem_id="sf-dub-tool"):
            gr.HTML(tema.DUB_HEADING)
            with gr.Accordion("Nasıl çalışır?", open=False, elem_classes=["sf-help"]):
                gr.Markdown(
                    "1. **Döküm:** ses Gemini ile kelime zamanlarıyla yazıya dökülür; "
                    "'eee', 'ııı', 'hmm' gibi dolgular metinden atılır.\n"
                    "2. **Bloklar:** konuşma cümle sonlarından, kesilen dolguların yerinden "
                    "ve uzun duraklamalardan bloklara bölünür. Her blok orijinalde "
                    "başladığı saniyede başlar; dolgunun yeri **sessiz** kalır.\n"
                    "3. **Dublaj:** dublaj dili konuşma dilinden farklıysa bloklar, kendi "
                    "sürelerine sığacak şekilde çevrilir; aynıysa metin temizlenmiş hâliyle "
                    "yeniden seslendirilir. Uzun kalan blok en fazla %12 hızlanır, sesler "
                    "üst üste binmez.\n"
                    "4. **Süre:** çıkan ses kaynağın süresine **örneğine kadar** eşitlenir; "
                    "video verdiysen sesi değiştirilmiş MP4 de yazılır.\n\n"
                    "Tarayıcıdan en fazla 20 MB yüklenebilir; büyük videolar için dosyanın "
                    "bilgisayardaki yolunu yapıştır.")
            with gr.Row(elem_classes=["sf-tool-grid"]):
                with gr.Column(scale=2, min_width=0, elem_classes=["sf-tool-card", "sf-tool-editor"]):
                    gr.HTML(tema.panel_heading("01", "Kaynak ve ses", "Dosyanı ver, dili ve sesi seç."))
                    b.sd_dosya = gr.File(label="Video veya ses dosyası (20 MB'a kadar)",
                                         file_types=["audio", "video"])
                    b.sd_yol = gr.Textbox(label="ya da bilgisayardaki dosyanın yolu",
                                          placeholder=r"ör. C:\Users\…\Desktop\video.mp4")
                    with gr.Row():
                        b.sd_kaynak_dil = gr.Dropdown(_DILLER, value="tr", label="Konuşma dili")
                        b.sd_hedef_dil = gr.Dropdown(_DILLER, value="tr", label="Dublaj dili",
                                                     info="Aynı dil: çeviri yok, temiz yeniden seslendirme")
                    b.sd_ceviri_ai = gr.Dropdown(metin_ortak.ai_secenekleri(), value="gemini",
                                                 label="Çeviriyi yapan yapay zekâ")
                    b.sd_provider = gr.Radio(
                        [("Edge · anahtarsız, hızlı", "edge"),
                         ("Gemini · en doğal", "gemini"),
                         ("Chatterbox · ses klonu", "chatterbox")], value="gemini",
                        label="Ses servisi")
                    with gr.Group(visible=False) as b.sd_edge_box:
                        b.sd_edge_ses = gr.Dropdown(choices=ses_edge.VARSAYILAN.guvenli_sesler("tr"),
                                                    value=ilk_ses("tr"), label="Edge sesi")
                        with gr.Row():
                            b.sd_hiz = gr.Slider(-50, 50, value=0, step=5, label="Konuşma hızı (%)")
                            b.sd_ton = gr.Slider(-50, 50, value=0, step=5, label="Ton (Hz)")
                    with gr.Group(visible=True) as b.sd_gemini_box:
                        with gr.Row():
                            b.sd_gemini_model = gr.Dropdown(GEMINI_MODELS, value=GEMINI_MODELS[0],
                                                            label="Gemini modeli")
                            b.sd_gemini_ses = gr.Dropdown(VOICES, value="Charon", label="Gemini sesi")
                    b.sd_video = gr.Checkbox(value=True, label="Video verdiysem dublajlı MP4 de yaz")
                    b.sd_btn = gr.Button("🎙 Dublajı oluştur", variant="primary")
                    b.sd_durum = gr.Textbox(label="Durum", interactive=False, lines=7, value=SD_HAZIR)
                with gr.Column(scale=3, min_width=0, elem_classes=["sf-tool-card", "sf-tool-output"]):
                    gr.HTML(tema.panel_heading("02", "Dublaj", "Dinle, metni gör, dosyaları indir."))
                    b.sd_ses = gr.Audio(label="Dublaj sesi", type="filepath", interactive=False)
                    b.sd_metin = gr.Textbox(label="Dublaj metni", lines=12, interactive=False,
                                            buttons=["copy"])
                    b.sd_dosyalar = gr.File(label="Dosyalar (.mp4 · .wav · .srt · .vtt · .txt)",
                                            file_count="multiple", interactive=False)

    def bagla(self, b):
        b.sd_btn.click(sesten_dublaj_uret,
                       [b.sd_dosya, b.sd_yol, b.sd_kaynak_dil, b.sd_hedef_dil, b.sd_provider,
                        b.sd_edge_ses, b.sd_gemini_model, b.sd_gemini_ses, b.sd_hiz, b.sd_ton,
                        b.sd_ceviri_ai, b.sd_video],
                       [b.sd_durum, b.sd_ses, b.sd_metin, b.sd_dosyalar], concurrency_limit=1,
                       api_name=False)
        b.sd_hedef_dil.change(pj_dil_degisti, [b.sd_hedef_dil], [b.sd_edge_ses], api_name=False)
        b.sd_provider.change(
            lambda ad: [gr.Group(visible=ad == "edge"), gr.Group(visible=ad == "gemini")],
            [b.sd_provider], [b.sd_edge_box, b.sd_gemini_box], api_name=False)
