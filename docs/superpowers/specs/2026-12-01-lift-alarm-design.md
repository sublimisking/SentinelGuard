# Kaldırma alarmı (kamera ile) — tasarım

Tarih: 2026-12-01 · Durum: onaylandı

## Amaç ve neden
Kafe/kütüphane gibi yerlerde çalışan öğrenci ve mühendisler tuvalete giderken
PC'lerini bırakmak zorunda kalıyor. Koruma açıkken PC yerinden kaldırılırsa
siren çalarak hırsızı caydırmak istiyoruz. Sunucu gerektirmez; gizlilik
sözü (veri dışarı çıkmaz) bozulmaz.

## Hedefler
- Koruma açıkken kamera görüntüsü referansa göre büyük ölçüde değişirse
  (varsayılan %70) siren çalsın, PIN beklemeden.
- Ayrı bir ayar olarak açılıp kapanabilsin (varsayılan açık).
- Kamera yalnızca koruma aktifken açık olsun.

## Hedef dışı
- Telefon bildirimi, bekçi sunucusu/telefon bekçisi, tablet ve Mac/iPad
  (aşağıdaki yol haritasında).
- Görüntü kaydetme/gönderme (mevcut alarm fotoğrafı hariç).

## Yanlış başarı (anti-hedef)
Yanından geçen insan, ışık değişimi veya kendi kalkışımız sürekli yanlış
alarm üretiyorsa özellik başarısızdır.

## Yaklaşımlar
- A) Ardışık kare farkı: basit ama yavaş kaldırmayı kaçırır.
- B) Genel kayma ölçümü (phaseCorrelate): daha sağlam ama karmaşık.
- **Seçilen: referans kareye göre değişen piksel yüzdesi** (kullanıcının
  fikri). Basit, anlaşılır; zayıflıkları (yavaş kaldırma, ışık) referans
  kare ve ardışık kare şartıyla azaltılır.

## Tasarım
- Ayar: settings.json `motion.enabled` (varsayılan true) ve
  `motion.sensitivity` (low=%85, medium=%70, high=%50; varsayılan medium).
  Ayarlar penceresinde kamera ayarından ayrı.
- `monitors/motion_monitor.py` (şu an boş): arm olunca kamerayı açar,
  disarm olunca kapatır. Kare tarama ~5 kare/sn.
- Başlangıç: arm'dan 10 sn sonraki ilk kare referans olur.
- Algılama: küçült (örn. 160x120), gri, bulanıklaştır, referansla mutlak
  fark; fark > 25 olan piksel oranı eşiği ardışık 3 karede geçerse
  `MOTION_DETECTED` event_router'a gönderilir. Mevcut SecurityManager
  zaten bunu anında siren olarak işliyor.
- Referans ışık değişimine uyum için yavaşça güncellenir; ani değişimde
  güncellenmez.
- Kamera çakışması (builder kararı): CameraCapture alarmda kamerayı yeniden
  açar. İzleyici kamerayı tutarken çakışmasın diye izleyici son karesini
  fotoğraf olarak verir; CameraCapture'a "hazır kareyi kaydet" yolu eklenir.
- Kamera açılamazsa koruma sürer; olay geçmişine "kaldırma alarmı kapalı,
  kamera açılamadı" yazılır.
- Bilinen sınır: düz/boş duvara bakan kamerada görüntü az değişir, alarm
  kaçabilir.

## Test
Gerçek kamera olmadan sahte karelerle: sabit sahne, kaydırılmış sahne,
kararmış sahne, yavaş kayan sahne, tek karelik ışık sıçraması.

## Yol haritası (sırayla, ayrı tasarımlar)
1. Kaldırma alarmı + siren (bu belge)
2. Telefon bekçisi: PC koruma açıkken telefona sessiz sinyal gönderir;
   sinyal kesilirse telefon kendi alarmını çalar. Sunucusuz; telefonda
   uygulama gerekir; halka açık wifi yalıtımı için hotspot gerekebilir.
   Bildirim yalnızca koruma açıkken çalışır (spam/pil sorunu yok).
3. Bulut bekçisi (isteğe bağlı sonra): Telegram/ntfy + küçük sunucu.
4. Android tablet, sonra Mac ve iPad.
