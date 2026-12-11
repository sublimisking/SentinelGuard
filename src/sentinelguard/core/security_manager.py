import time


class SecurityManager:

    PIN_TIMEOUT_SECONDS = 10.0

    # Ilk 3 yanlis denemeden sonra artan bekleme (saniye).
    FREE_PIN_ATTEMPTS = 3
    LOCKOUT_STEPS = (5.0, 10.0, 20.0, 40.0, 60.0)

    ALARM_EVENTS = frozenset({
        "POWER_DISCONNECTED",
        "USB_CONNECTED",
        "USB_DISCONNECTED",
        "INPUT_DETECTED",
        "MOTION_DETECTED",
        "CAMERA_OBSTRUCTED",
        "PERSON_DETECTED",
    })

    def __init__(
        self,
        alarm_manager,
        pin_verifier=None,
        clock=None,
        alarm_starter=None
    ):
        self.alarm_manager = alarm_manager
        # Tek siren baslatma girisi; verilmezse dogrudan alarm_manager.
        self.alarm_starter = alarm_starter
        # Son kabul edilen olay siren calarken mi geldi (kaydi isaretlemek icin).
        self.last_event_followup = False
        self.pin_verifier = pin_verifier
        self.clock = clock if clock is not None else time.monotonic

        self.is_armed = False
        self.pin_deadline = None
        self.pin_timeout_triggered = False
        self.failed_pin_attempts = 0
        self.lockout_until = None
        self._alarm_cause = None

    @property
    def alarm_cause(self):
        """Oturumda sireni ilk baslatan neden (olay tipi); siren yoksa None."""
        return self._alarm_cause

    def _siren_active(self) -> bool:
        return bool(getattr(self.alarm_manager, "alarm_active", False))

    def _start_alarm(self, cause: str):
        # Ilk neden, baslatma basarisiz olsa da once kaydedilir.
        if self._alarm_cause is None:
            self._alarm_cause = cause
        self._run_starter(cause)

    def _run_starter(self, cause: str):
        if self.alarm_starter is not None:
            self.alarm_starter(cause)
        else:
            self.alarm_manager.start_alarm()

    def retry_alarm(self):
        """Neden varken siren susmussa yeniden baslatir (fail-closed)."""
        if (
            self.is_armed
            and self._alarm_cause is not None
            and not self._siren_active()
        ):
            self._run_starter(self._alarm_cause)

    def start_fault_alarm(self, cause: str):
        """Sensor/izleme arizasi icin sireni tek noktadan baslatir."""
        self._start_alarm(cause)

    def lockout_remaining(self) -> float:
        """Yanlis denemeler yuzunden kalan bekleme suresi (saniye)."""
        if self.lockout_until is None:
            return 0.0
        return max(0.0, self.lockout_until - self.clock())

    def _reset_pin_attempts(self):
        self.failed_pin_attempts = 0
        self.lockout_until = None

    def _register_failed_pin(self):
        self.failed_pin_attempts += 1
        extra = self.failed_pin_attempts - self.FREE_PIN_ATTEMPTS

        if extra > 0:
            index = min(extra, len(self.LOCKOUT_STEPS)) - 1
            self.lockout_until = (
                self.clock() + self.LOCKOUT_STEPS[index]
            )

    def arm(self):

        if self.is_armed:
            return

        self.is_armed = True
        self.pin_deadline = None
        self.pin_timeout_triggered = False
        self._alarm_cause = None
        self._reset_pin_attempts()

        print("SentinelGuard koruma modu aktif.")

    def disarm(self):

        if not self.is_armed:
            return

        self.is_armed = False
        self.pin_deadline = None
        self.pin_timeout_triggered = False
        self._alarm_cause = None
        self._reset_pin_attempts()

        self.alarm_manager.stop_alarm()

        print("SentinelGuard koruma modu kapatildi.")

    def handle_event(self, event_type: str) -> bool:

        if not self.is_armed:
            return False

        if event_type not in self.ALARM_EVENTS:
            print(f"Taninmayan olay: {event_type}")
            return False

        # Siren calarken gelen olay kaydedilir ama yeni alarm/PIN suresi baslatmaz.
        self.last_event_followup = (
            self._alarm_cause is not None and self._siren_active()
        )
        if self.last_event_followup:
            return True

        # Klavye/fare icin PIN suresi baslat.
        if event_type == "INPUT_DETECTED":

            if self.pin_deadline is not None:
                return False

            self.pin_deadline = (
                self.clock() + self.PIN_TIMEOUT_SECONDS
            )

            print("Giris algilandi. PIN icin 10 saniye.")
            return True

        # Diger guvenlik olaylari aninda alarm verir.
        self._start_alarm(event_type)
        return True

    def check_pin_timeout(self) -> bool:

        if not self.is_armed:
            return False

        if self.pin_deadline is None:
            return False

        if self.pin_timeout_triggered:
            return False

        # Siren baska bir nedenle caliyorsa sure dolumu yeni olay degildir.
        if self._alarm_cause is not None and self._siren_active():
            return False

        if self.clock() < self.pin_deadline:
            return False

        self.pin_timeout_triggered = True
        self._start_alarm("PIN_TIMEOUT")

        print("PIN suresi doldu!")
        return True

    
    def submit_pin(self, pin: str) -> bool:

        # Koruma aktif degilse PIN dogrulama yapma.
        if not self.is_armed:
            return False

        # PIN dogrulama sistemi bagli olmali.
        if self.pin_verifier is None:
            return False

        # Bekleme suresi dolduysa once bunu isle.
        self.check_pin_timeout()

        # Bekleme suresindeyken PIN'e bakma (tahmin saldirisini yavaslat).
        if self.lockout_remaining() > 0:
            print("PIN denemesi gecici olarak kilitli.")
            return False

        # Gercek PIN kaydiyla dogrula.
        if not self.pin_verifier(pin):
            self._register_failed_pin()
            print("Yanlis PIN.")
            return False

        # PIN dogruysa korumayi kapat.
        self.disarm()

        return True

