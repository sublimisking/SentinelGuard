# SentinelGuard — Kalan işler (2026-12-01 itibarıyla)

Bu not, token/oturum bittiğinde işe kaldığın yerden devam etmek içindir.

## Şu anki durum
- Dal: `feature/lift-alarm` (main'e **birleştirilmedi**, sürüm **çıkarılmadı**).
- Kaldırma alarmı 6 görevle yazıldı, görev görev kontrolden geçti; tüm dal son kontrolünden
  ve düzeltme dalgasının yeniden kontrolünden geçti (236 test geçiyor).
- Düzeltme dalgası: ışık değişimi artık alarm vermiyor, PIN penceresi açıkken hareket alarmı
  bekliyor, referans kare kısmi örtmede uyum sağlıyor, arm durum satırı kamerayı söylüyor.
- Plan: `docs/superpowers/plans/2026-12-01-lift-alarm.md`
- Tasarım: `docs/superpowers/specs/2026-12-01-lift-alarm-design.md`

## Bilinen sınırlar (kullanıcıya söylenmeli)
- **Kamera örtülür/kapak kapanırsa alarm ÇALMAZ.** Işık düzeltmesi kararan görüntüyü
  "ışık değişimi" sayıyor (lambayı kapatınca yanlış alarm olmasın diye). README ve ayar
  kartına yazılmalı.
- **Orta hassasiyet düşük kontrastlı odalarda gerçek kaldırmayı kaçırabilir.** Sentetik
  testte en iyi durumda 0,77-0,80 çıkıyor (eşik 0,70); gri aralığı 80-180 olan sahnede Orta
  kaçırıyor, Yüksek yakalıyor. Eşikleri gerçek kamerayla kalibre et ya da varsayılanı Yüksek yap.

## Birleştirmeden önce yapılacaklar
1. Düzeltme dalgası bittiyse tek bir kapsamlı yeniden kontrol (düzeltme aralığı için).
2. **Gerçek donanımda elle deneme (en az 10 dk):** Orta ve Yüksek hassasiyette
   - koruma aç, kalk, geri dön, otur → siren çalmamalı (PIN penceresi sırasında)
   - lambayı aç/kapat, ekran kararması → siren çalmamalı
   - PC'yi kaldır → siren çalmalı
   - PIN ile kapatınca kamera ışığı sönmeli (disarm sonrası kamera serbest kalıyor mu)
3. `.venv/Scripts/python -m pytest` (sistem Python'u değil) hepsi geçmeli.
4. Sonra main'e birleştir. Yayın için sürümü **her dosyada** artır (pyproject, APP_VERSION,
   arayüz etiketi, installer script), eski etiketi yeniden kullanma.

## Ürün kararı bekleyenler
- Güncelleyen kullanıcılar için kaldırma alarmı varsayılan açık: kamera habersiz açılıyor.
  Şimdilik sadece koruma açılırken durum satırı uyarıyor. İstersen tek seferlik bir
  bilgilendirme penceresi ekle.
- Kamera kapağı kapalı / lens örtülü: siyah kare referans olur, alarm sessizce işlevsiz kalır.
  "Kamera kullanılamıyor" uyarısı eklenebilir.
- Zoom/Teams kamerayı tutuyorsa hata sadece olay geçmişinde görünüyor; kullanıcı kalkıp
  gittiğinde bunu fark etmez. Durum/tepsi uyarısı düşünülebilir.

## Ertelenen küçük notlar (kod kalitesi)
- `set_motion_settings` iki ayrı dosya yazımı yapıyor (tek yazıma indirilebilir).
- `MOTION_UNAVAILABLE` kaydı `ARMED` kaydından önce düşüyor; okuma hatası metni "kamera açılamadı" diyor.
- Hazır kare fotoğraf yolu için tek-uçuş (single-flight) testi yok; kare sahiplik notu yok.
- Bayat thread kamerayı tutabilir (iptal edilebilir açma yok), kayıtlı hata olarak kalıyor.
- README giriş paragrafı kaldırma alarmından bahsetmiyor (özellik listesinde var).
- Ayar yazımı yerinde üzerine yazıyor, atomik değil (mevcut kalıp).

## Yol haritası (tasarımdan)
1. Kaldırma alarmı + siren (bu dal)
2. **Telefon bekçisi:** PC koruma açıkken telefona sessiz sinyal gönderir; sinyal kesilirse
   telefon kendi alarmını çalar. Sunucusuz, telefonda uygulama gerekir; halka açık wifi
   yalıtımı için hotspot gerekebilir. Bildirim yalnız koruma açıkken çalışır.
   → Önce kendi brainstorm + tasarım belgesi yazılmalı.
3. Bulut bekçisi (isteğe bağlı): Telegram/ntfy + küçük sunucu.
4. Android tablet, sonra Mac ve iPad.
