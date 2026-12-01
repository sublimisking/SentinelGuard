# Kaldırma Alarmı Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Koruma açıkken kamera görüntüsü referans kareye göre büyük ölçüde değişirse (PC kaldırıldı) PIN beklemeden siren çalsın.

**Architecture:** Saf bir `MotionDetector` (kare in, bool out) ve kamerayı arka plan thread'inde okuyan `MotionMonitor`. Thread Tk'ye dokunmaz; ana thread `tick()` içinde `check_motion()` çağırıp `MOTION_DETECTED` olayını mevcut `SecurityEventRouter`'a iletir. Mevcut `SecurityManager` bu olayı zaten anında siren olarak işliyor.

**Tech Stack:** Python, OpenCV (`opencv-python-headless`, numpy onunla gelir), customtkinter, pytest. Testler: `.venv/Scripts/python -m pytest` (sistem Python'u değil; 20 collection hatası verir).

**Spec:** `docs/superpowers/specs/2026-12-01-lift-alarm-design.md`

## Global Constraints

- Ayarlar `settings.json` içinde: `motion.enabled` (bool, varsayılan `true`), `motion.sensitivity` (`"low"|"medium"|"high"`, varsayılan `"medium"`; geçersiz değer → `"medium"`).
- Eşikler (değişen piksel oranı): low = 0.85, medium = 0.70, high = 0.50.
- Referans kare: koruma açıldıktan 10 sn sonraki ilk kare. Piksel "değişti" sayılır: gri bulanık karede mutlak fark > 25. Eşik ardışık **3** karede aşılırsa alarm.
- Kare işleme: 160x120'ye küçült, gri, `GaussianBlur((5,5))`. Okuma ~5 kare/sn (0.2 sn aralık).
- Referans yalnız değişim oranı < 0.10 iken yavaşça güncellenir (alpha 0.05); ani değişimde güncellenmez.
- Kamera yalnızca koruma aktifken açık; disarm/kapanışta serbest bırakılır.
- Görüntü kaydedilmez/gönderilmez; tek istisna mevcut alarm fotoğrafı.
- Kaldırma alarmı PIN penceresi beklemeden siren çalar (`MOTION_DETECTED` zaten `SecurityManager.ALARM_EVENTS` içinde).
- Kamera açılamazsa koruma sürer; olay geçmişine bir kez `MOTION_UNAVAILABLE` ("Kaldırma alarmı kapalı, kamera açılamadı") yazılır.
- Kullanıcıya görünen metinler Türkçe. Testler gerçek kamera kullanmaz.

## Review Focus

- Kamera başka uygulamada/izin yok: koruma devam eder, tek kayıt yazılır, çökme yok (Task 3, 5).
- Çalışma sırasında kare okunamaz (kamera çıkarıldı): thread çökmez, tek hata kaydı, koruma sürer (Task 3).
- Kare boyutu aniden değişir veya `None` kare gelir: yok sayılır / referans sıfırlanır, çökme yok (Task 2).
- Disarm → yeniden arm: eski thread bitmiş, kamera serbest, ikinci thread sızmaz; kapanışta takılma yok (Task 3, 5).
- Tek karelik ışık/pozlama sıçraması ve ayrılma süresi içindeki hareket alarm vermez (Task 2).
- Bozuk/eksik settings.json ve bilinmeyen hassasiyet değeri varsayılana düşer (Task 1).

---

### Task 1: Kaldırma alarmı ayarları

**Files:**
- Modify: `src/sentinelguard/core/camera_capture.py` (ayar yazımını genelle)
- Create: `src/sentinelguard/core/motion_settings.py`
- Test: `tests/test_motion_settings.py`

**Interfaces:**
- Produces (camera_capture.py): `save_setting(section: str, key: str, value, settings_path: str | Path | None = None) -> None` — `save_camera_enabled` bunu çağırır, davranışı değişmez.
- Produces (motion_settings.py):
  - `SENSITIVITY_THRESHOLDS = {"low": 0.85, "medium": 0.70, "high": 0.50}`
  - `load_motion_enabled(settings_path=None) -> bool`
  - `save_motion_enabled(enabled: bool, settings_path=None) -> None`
  - `load_motion_sensitivity(settings_path=None) -> str`
  - `save_motion_sensitivity(value: str, settings_path=None) -> None` (geçersiz değerde `ValueError`)

- [ ] **Step 1: Write the failing tests** in `tests/test_motion_settings.py`:
  `test_defaults_when_file_missing` (enabled True, sensitivity "medium"), `test_roundtrip_enabled_and_sensitivity`, `test_unknown_sensitivity_in_file_falls_back_to_medium`, `test_corrupt_json_falls_back_to_defaults`, `test_saving_motion_keeps_camera_setting` (camera.enabled False kalır), `test_save_invalid_sensitivity_raises`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_motion_settings.py -v` → FAIL (modül yok).
- [ ] **Step 3: Implement** `save_setting` (mevcut `save_camera_enabled` gövdesinden çıkar; `test_camera_capture.py` değişmeden geçmeli) ve `motion_settings.py` (okuma için `camera_capture._read_settings`, yazma için `save_setting`).
- [ ] **Step 4: Run** `.venv/Scripts/python -m pytest tests/test_motion_settings.py tests/test_camera_capture.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: add lift alarm settings`

### Task 2: MotionDetector (saf algılama)

**Files:**
- Create: `src/sentinelguard/monitors/motion_detector.py`
- Test: `tests/test_motion_detector.py`

**Interfaces:**
- Consumes: `SENSITIVITY_THRESHOLDS` (Task 1).
- Produces: `class MotionDetector` —
  - `__init__(self, sensitivity: str = "medium", settle_seconds: float = 10.0, pixel_diff: int = 25, required_frames: int = 3)`
  - `reset(self, now: float) -> None` — ayrılma süresini `now`'dan başlatır, referansı siler, tetiği açar.
  - `update(self, frame, now: float) -> bool` — BGR `numpy` karesi. Alarm koşulu **ilk** sağlandığında `True`, sonrasında `reset` edilene kadar `False`. `None` kare → `False`.
  - `last_ratio: float` (son hesaplanan değişen piksel oranı; testler için).

- [ ] **Step 1: Write the failing tests** (sentetik `numpy` kareleri; dokulu rastgele görüntü, sabit `np.random.default_rng(0)`):
  `test_static_scene_never_triggers`, `test_frames_during_settle_period_are_ignored` (settle içinde tamamen farklı kare → False, sonra o kare referans olur), `test_large_shift_for_three_consecutive_frames_triggers`, `test_two_changed_frames_then_normal_does_not_trigger`, `test_single_frame_flash_does_not_trigger`, `test_gradual_change_against_reference_triggers_eventually` (görüntü adım adım kaydırılır/karartılır; referansa göre sonunda True), `test_person_sized_local_change_does_not_trigger` (karenin ~%20'si değişir), `test_sensitivity_high_triggers_at_55_percent_change_medium_does_not`, `test_triggers_only_once_until_reset`, `test_none_frame_and_size_change_do_not_crash` (boyut değişince referans yeniden alınır, alarm yok).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_motion_detector.py -v` → FAIL.
- [ ] **Step 3: Implement** `motion_detector.py` Global Constraints'teki işleme ve referans güncelleme kurallarıyla.
- [ ] **Step 4: Run** testler → PASS.
- [ ] **Step 5: Commit** `feat: add lift alarm motion detector`

### Task 3: MotionMonitor (kamera thread'i)

**Files:**
- Modify: `src/sentinelguard/core/camera_capture.py` (modül düzeyi `open_camera(cv2)` çıkar; `CameraCapture._open_camera` ona devreder)
- Create: `src/sentinelguard/monitors/motion_monitor.py` (şu an boş dosya)
- Test: `tests/test_motion_monitor.py`

**Interfaces:**
- Consumes: `MotionDetector` (Task 2).
- Produces (`camera_capture.py`): `open_camera(cv2) -> cv2.VideoCapture` (CAP_DSHOW sonra varsayılan backend; açılamazsa `RuntimeError(PRIVACY_HINT)`).
- Produces (`motion_monitor.py`): `class MotionMonitor` —
  - `__init__(self, event_router, open_camera=None, frame_interval: float = 0.2, clock=time.monotonic)`; `open_camera` verilmezse gerçek kamera, testte sahte kamera enjekte edilir (`read() -> (ok, frame)`, `release()`).
  - `start_session(self, sensitivity: str = "medium") -> None` — thread'i başlatır; zaten çalışıyorsa önce `stop_session`.
  - `stop_session(self) -> None` — thread'i durdurur, kamerayı bırakır, en çok ~2 sn bekler.
  - `check_motion(self) -> bool` — **ana thread** çağırır; thread alarm görmüşse `event_router.handle_event("MOTION_DETECTED")` çağırır, bir oturumda bir kez.
  - `latest_frame(self)` — son geçerli kare kopyası veya `None`.
  - `take_error(self) -> str | None` — kamera açılamadı/koptu hatasını bir kez verir, sonra `None`.
  - `running: bool`

- [ ] **Step 1: Write the failing tests** (sahte kamera + sahte `event_router` `Mock`, `frame_interval` çok küçük, `settle_seconds` sahte saatle): `test_triggers_motion_event_on_main_thread_call_only` (thread olayı kendisi göndermez; `check_motion` gönderir), `test_motion_event_sent_once_per_session`, `test_camera_open_failure_sets_error_and_does_not_raise` (`take_error()` bir kez döner), `test_read_failures_mid_session_set_error_and_thread_survives`, `test_stop_session_releases_camera_and_joins`, `test_restart_after_stop_works_and_leaves_single_thread` (`threading.enumerate()` ile say), `test_latest_frame_is_none_before_first_frame_and_a_copy_after`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_motion_monitor.py -v` → FAIL.
- [ ] **Step 3: Implement** `motion_monitor.py`. Thread kamerayı kendi içinde açar (açma yavaş olabilir, UI'yi bloklamasın); kare hatalarında kısa bekleyip yeniden dener, 3 sn üst üste okunamazsa hatayı bir kez kaydeder ve denemeye devam eder.
- [ ] **Step 4: Run** testler + `tests/test_camera_capture.py` → PASS.
- [ ] **Step 5: Commit** `feat: add motion monitor camera thread`

### Task 4: Hazır kareyi alarm fotoğrafı yap

**Files:**
- Modify: `src/sentinelguard/core/camera_capture.py`
- Test: `tests/test_camera_capture.py`

**Interfaces:**
- Produces: `CameraCapture.capture_async(self, on_done, frame=None) -> bool` — `frame` verilirse kamera açılmaz; kare JPEG olarak yazılır, `prune()` çalışır, `on_done(path, None)`; yazılamazsa `on_done(None, hata)`. `frame=None` davranışı değişmez.
- Produces: `CameraCapture.save_frame(self, frame) -> Path` (yazamazsa `RuntimeError("Fotoğraf diske yazılamadı.")`).

- [ ] **Step 1: Write the failing tests** (mevcut `fake_cv2` fixture ile): `test_capture_async_with_frame_does_not_open_camera` (`FakeVideoCapture.created == 0`, dosya oluşur), `test_capture_with_frame_respects_max_photos`, `test_save_frame_write_failure_reports_error`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_camera_capture.py -v` → yeni testler FAIL.
- [ ] **Step 3: Implement** `save_frame` (mevcut `capture_once` içindeki yazma+prune kısmını paylaşır) ve `capture_async(..., frame=None)`.
- [ ] **Step 4: Run** tüm `test_camera_capture.py` → PASS.
- [ ] **Step 5: Commit** `feat: save ready frame as alarm photo`

### Task 5: Uygulamaya bağlama

**Files:**
- Modify: `src/sentinelguard/app.py` (`__init__` ~76-99, `_start_photo_capture` ~175, `activate_protection` ~395, `tick` ~428, `stop_monitors` ~463)
- Test: `tests/test_motion_integration.py`

**Interfaces:**
- Consumes: `MotionMonitor`, `load_motion_enabled`, `load_motion_sensitivity`, `save_motion_enabled`, `save_motion_sensitivity`, `CameraCapture.capture_async(on_done, frame=)`.
- Produces: `SentinelGuardApp.motion_monitor`; `get_motion_settings(self) -> tuple[bool, str]`; `set_motion_settings(self, enabled: bool, sensitivity: str) -> None`; `MainWindow(..., on_get_motion_settings=None, on_set_motion_settings=None)` parametreleri (Task 6 kullanır).

- [ ] **Step 1: Write the failing tests** (mevcut `test_camera_capture.py` içindeki `SentinelGuardApp`-taklit yöntemini örnek al; `MotionMonitor` yerine `Mock`): `test_activate_protection_starts_motion_monitor_when_enabled`, `test_motion_not_started_when_setting_disabled`, `test_stop_monitors_stops_motion_monitor`, `test_tick_calls_check_motion_when_armed`, `test_motion_error_logged_once_as_motion_unavailable_and_protection_continues`, `test_motion_monitor_failure_in_start_does_not_abort_arming`, `test_alarm_photo_uses_motion_latest_frame_when_available` (`capture_async` `frame=` ile çağrılır) ve `..._falls_back_to_normal_capture_without_frame`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_motion_integration.py -v` → FAIL.
- [ ] **Step 3: Implement.** `MotionMonitor(self.event_router)` oluştur (hata olursa `None`, kamera modülündeki kalıpla). `activate_protection` içinde diğer monitörlerden sonra, **kendi try/except'iyle** başlat (kamera hatası `ARM_FAILED` olmasın). `tick`'te `check_motion()` ve `take_error()` → tek `MOTION_UNAVAILABLE` ("Kaldırma alarmı kapalı, kamera açılamadı", kategori `system`) kaydı. `stop_monitors`'a ekle. `_start_photo_capture` motion monitörün `latest_frame()` karesini verir.
- [ ] **Step 4: Run** `.venv/Scripts/python -m pytest -q` → hepsi PASS (önceki 178 + yeniler).
- [ ] **Step 5: Commit** `feat: wire lift alarm into protection session`

### Task 6: Ayarlar kartı, README, elle doğrulama

**Files:**
- Modify: `src/sentinelguard/ui/main_window.py` (kamera kartı ~550-627 örnek alınır)
- Modify: `README.md`
- Test: elle Tk doğrulaması (UI'nin otomatik testi yok)

**Interfaces:**
- Consumes: `on_get_motion_settings() -> tuple[bool, str]`, `on_set_motion_settings(enabled: bool, sensitivity: str)` (Task 5).

- [ ] **Step 1: Implement** "Kaldırma Alarmı" kartı: "Cihaz kaldırılınca siren çal" `CTkSwitch` + Düşük/Orta/Yüksek `CTkSegmentedButton`; anahtar kapalıyken segment devre dışı; hata olursa önceki değere dön (`_on_camera_switch` kalıbı).
- [ ] **Step 2: Elle doğrula:** `.venv/Scripts/python -m sentinelguard.main` ile kartı aç, anahtar/hassasiyet değiştir, `settings.json`'da `motion` bölümünü gör; koruma aç, 10 sn bekle, PC'yi/kamerayı kaldır → siren; kamera ışığı disarm sonrası söndü.
- [ ] **Step 3: README:** özellik listesine kaldırma alarmı; gizlilik notuna "koruma sırasında kamera açılır, görüntü kaydedilmez/gönderilmez; yalnızca alarm fotoğrafı yerel saklanır".
- [ ] **Step 4: Run** `.venv/Scripts/python -m pytest -q` → PASS.
- [ ] **Step 5: Commit** `feat: lift alarm settings card and docs`

---

**Sürüm notu:** Yayın bu planın dışında. İstenirse yeni sürüm olarak (tüm dosyalarda sürüm artırımı, yeniden etiketleme yok) ayrıca çıkarılır.
