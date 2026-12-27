import logging
from dataclasses import dataclass
import time


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Decision:
    kind: str
    event: str | None = None

    def __bool__(self):
        return self.kind != "IGNORE"


IGNORE = Decision("IGNORE")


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
        "ALL_SENSORS_FAILED",
        "MONITOR_ERROR",
        "APP_KILLED",
        "LID_CLOSED",
    })

    def __init__(
        self,
        alarm_manager,
        pin_verifier=None,
        clock=None,
        on_pin_check=None,
        on_before_disarm=None
    ):
        self.alarm_manager = alarm_manager
        self.on_pin_check = on_pin_check
        self.on_before_disarm = on_before_disarm
        self.pin_verifier = pin_verifier
        self.clock = clock if clock is not None else time.monotonic

        self.is_armed = False
        self._alarm_cause = None
        self.pin_deadline = None
        self.pin_timeout_triggered = False
        self.failed_pin_attempts = 0
        self.lockout_until = None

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
        self._alarm_cause = None
        self.pin_deadline = None
        self.pin_timeout_triggered = False
        self._reset_pin_attempts()

        logger.info("SentinelGuard koruma modu aktif.")

    def disarm(self):

        if not self.is_armed:
            return

        if self.on_before_disarm is not None:
            self.on_before_disarm()  # USB Shield lease sirena/UI'dan once birakilir

        self.is_armed = False
        self._alarm_cause = None
        self.pin_deadline = None
        self.pin_timeout_triggered = False
        self._reset_pin_attempts()

        self.alarm_manager.stop_alarm()

        logger.info("SentinelGuard koruma modu kapatildi.")

    @property
    def alarm_cause(self):
        return self._alarm_cause

    def _alarm(self, cause):
        self._alarm_cause = cause
        self.pin_deadline = None
        return Decision("ALARM", cause)

    def handle_event(self, event_type):
        if not self.is_armed or event_type not in self.ALARM_EVENTS:
            return IGNORE
        if self.alarm_cause is not None:
            return Decision("FOLLOWUP", event_type)
        if event_type == "INPUT_DETECTED":
            if self.pin_deadline is not None:
                return IGNORE
            self.pin_deadline = self.clock() + self.PIN_TIMEOUT_SECONDS
            return Decision("PIN_WINDOW", event_type)
        return self._alarm(event_type)

    def check_pin_timeout(self):
        if self.pin_deadline is None or self.clock() < self.pin_deadline:
            return IGNORE
        self.pin_timeout_triggered = True
        return self._alarm("PIN_TIMEOUT")

    def submit_pin(self, pin: str) -> bool:

        # Koruma aktif degilse PIN dogrulama yapma.
        if not self.is_armed:
            return False

        # PIN dogrulama sistemi bagli olmali.
        if self.pin_verifier is None:
            return False

        if self.on_pin_check is not None:
            self.on_pin_check()

        # Bekleme suresindeyken PIN'e bakma (tahmin saldirisini yavaslat).
        if self.lockout_remaining() > 0:
            logger.info("PIN denemesi gecici olarak kilitli.")
            return False

        # Gercek PIN kaydiyla dogrula.
        if not self.pin_verifier(pin):
            self._register_failed_pin()
            logger.info("Yanlis PIN.")
            return False

        # PIN dogruysa korumayi kapat.
        self.disarm()

        return True

