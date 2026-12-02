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

## Gerçek denemeden sonra yapılanlar (2026-12-02)
Kullanıcı gerçek PC'de denedi: Düşük ayarda kaldırma alarm vermedi, Orta/Yüksek çalıştı ama
alarm ~2 sn geç çalıyordu, parmakla lens kapatınca alarm yoktu. Yapılanlar:
- Eşikler iki kez indirildi; şimdi Düşük %60, Orta %45, Yüksek %30 (tahmin; `tools/camera_probe.py` ile ayarlanmalı).
- Algılama: 2 ardışık kare (önceden 3), 0,1 sn aralık, kamera sürekli okunuyor (eski kare birikmesin).
- Yeni `CAMERA_OBSTRUCTED` alarmı: kare düz/karanlıksa (kontrast < 6 ya da parlaklık < 20)
  0,5 sn sürerse doğrudan siren. Düz kare asla referans olmaz.
- Olay geçmişine alarm nedeni yazılıyor ("değişim %72" / "kontrast 3, parlaklık 8").
- Siren konsol çıktısına "baslatmadan beri X sn" eklendi (ses aygıtı geçişi dahil gecikme ölçümü).
- **Ölçüm aracı:** `.venv\Scripts\python tools\camera_probe.py --seconds 60 --sensitivity medium`
  (siren çalmaz; parlaklık, kontrast, değişim oranı, kaldırma/kapatma gecikmesi yazar).

## Hâlâ açık
- Siren gecikmesinin ses cihazı geçişi kısmı ölçülmedi (konsolda "baslatmadan beri" satırına bak).
  Büyükse ses hazırlığı koruma açılırken yapılmalı.
- Arm anında kamera zaten örtülüyse (referans hiç alınamaz) şimdilik uyarı yok, koruma sessizce işlevsiz.
- Kapatma eşikleri (kontrast 6 / parlaklık 20) gerçek kamerayla doğrulanmadı.
- Düşük kontrastlı odalarda Orta hassasiyet kaçırabilir; gerçek verilerle kalibre et.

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
