# Bu projede kod yazan ajan için kurallar

- Önce `SPEC.md` okunur; kapsam dışındaki bir şey eklenmez.
- `core/` Pygame kullanmaz. Ekranlar `screens/`, çizim parçaları `ui/` içindedir.
- Fonksiyon adları İngilizce, açıklamalar ve ekrandaki yazılar Türkçedir. Dosyalar UTF-8'dir.
- Kamera 640x480'de kalır.
- Model cevabına güvenilmez: ekrana giden her açıklama `core/explanation.py` kurallarından geçer.
- Kodda anahtar ya da servis adresi yazmaz; hepsi `.env` içindedir. Belge metni `izler/` klasörüne yazılmaz.
- Prompt, şema ya da arama değişirse `tools/okuma_eval.py` yeniden koşulur. Vaka, model geçsin diye yumuşatılmaz.
- Belgelere yalnızca ölçülmüş sayı yazılır. Biten iş `docs/kod-aciklamasi.md` dosyasına eklenir.
- Commit ve push için proje sahibinden onay alınır.

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .
.venv\Scripts\python tools\okuma_eval.py --esik 22
```
