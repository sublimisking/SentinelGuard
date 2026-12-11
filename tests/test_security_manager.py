from sentinelguard.core.security_manager import SecurityManager

class FakeAlarmManager:

    def __init__(self):
        self.start_count = 0
        self.stop_count = 0
        self.alarm_active = False

    def start_alarm(self):
        self.start_count += 1
        self.alarm_active = True

    def stop_alarm(self):
        self.stop_count += 1
        self.alarm_active = False

def test_alarm_when_armed():
    # 1. hazirlik
    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    # 2. Koruma modunu ac

    security.arm()

    # 3. Sahte bir sarj kesintisi bildir
    result = security.handle_event("POWER_DISCONNECTED")

    # 4. bekledigimiz sonuclari kontrol et
    assert result is True
    assert fake_alarm.start_count == 1
    assert fake_alarm.stop_count == 0

def test_event_is_rejected_when_not_armed():
    # 1. hazirlik
    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    # 2. Sahte bir sarj kesintisi bildir
    result = security.handle_event("POWER_DISCONNECTED")

    # . bekledigimiz sonuclari kontrol et
    assert result is False
    assert fake_alarm.start_count == 0
    assert fake_alarm.stop_count == 0

def test_alarm_stops_when_disarmed():
    # 1. hazirlik
    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    # 2. Koruma modunu ac
    security.arm()

    # 3. Sahte bir sarj kesintisi bildir
    result = security.handle_event("POWER_DISCONNECTED")

    # 4. bekledigimiz sonuclari kontrol et
    assert result is True
    assert fake_alarm.start_count == 1

    # 5. Koruma modunu kapat
    security.disarm()

    # 6. Sahte bir sarj kesintisi bildir
    result = security.handle_event("POWER_DISCONNECTED")

    # 7. bekledigimiz sonuclari kontrol et
    assert result is False
    assert fake_alarm.start_count == 1
    assert fake_alarm.stop_count == 1

def test_invalid_event_is_rejected():
    # 1. hazirlik
    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    # 2. Koruma modunu ac
    security.arm()

    # 3. Sahte bir gecersiz olay bildir
    result = security.handle_event("SOMETHING_RANDOM")

    # 4. bekledigimiz sonuclari kontrol et
    assert result is False
    assert fake_alarm.start_count == 0
    assert fake_alarm.stop_count == 0

def test_events_while_siren_active_do_not_restart_alarm():

    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    security.arm()

    result1 = security.handle_event("POWER_DISCONNECTED")
    result2 = security.handle_event("POWER_DISCONNECTED")

    assert result1 is True
    assert result2 is True
    assert security.last_event_followup is True
    assert fake_alarm.start_count == 1
    assert fake_alarm.stop_count == 0

def test_disarm_stops_alarm_and_rejects_future_events():


    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    security.arm()

    security.handle_event("POWER_DISCONNECTED")

    security.disarm()

    result = security.handle_event("USB_CONNECTED")

    assert result is False
    assert fake_alarm.start_count == 1
    assert fake_alarm.stop_count == 1

def test_disarm_twice_stops_alarm_only_once():

    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    security.arm()

    security.handle_event("POWER_DISCONNECTED")

    security.disarm()
    security.disarm()

    assert security.is_armed is False
    assert fake_alarm.start_count == 1
    assert fake_alarm.stop_count == 1

def test_rearm_after_disarm():

    fake_alarm = FakeAlarmManager()
    security = SecurityManager(fake_alarm, alarm_starter=lambda cause: fake_alarm.start_alarm())

    security.arm()
    result1 = security.handle_event("POWER_DISCONNECTED")
    security.disarm()

    security.arm()
    result2 = security.handle_event("USB_CONNECTED")

    assert result1 is True
    assert result2 is True
    assert fake_alarm.start_count == 2
    assert fake_alarm.stop_count == 1


import pytest


@pytest.mark.parametrize("event_type", [
    "POWER_DISCONNECTED",
    "USB_CONNECTED",
    "USB_DISCONNECTED",
    "INPUT_DETECTED",
    "MOTION_DETECTED",
    "PERSON_DETECTED",
])
def test_all_valid_events_types(event_type):

    alarm = FakeAlarmManager()
    security = SecurityManager(alarm, alarm_starter=lambda cause: alarm.start_alarm())

    security.arm()

    result = security.handle_event(event_type)

    assert result is True

    if event_type == "INPUT_DETECTED":
        # Klavye/fare: alarm degil, PIN sayaci baslar.
        assert alarm.start_count == 0
        assert security.pin_deadline is not None

    else:
        # Diger olaylar aninda alarm baslatir.
        assert alarm.start_count == 1

def _armed(clock=None):
    fake = FakeAlarmManager()
    security = SecurityManager(fake, alarm_starter=lambda cause: fake.start_alarm(), clock=clock)
    security.arm()
    return security, fake


def test_alarm_cause_keeps_first_trigger():
    security, fake = _armed()
    assert security.alarm_cause is None
    security.handle_event("USB_CONNECTED")
    security.handle_event("MOTION_DETECTED")
    assert security.alarm_cause == "USB_CONNECTED"


def test_alarm_cause_reset_by_arm_and_disarm():
    security, _ = _armed()
    security.handle_event("MOTION_DETECTED")
    security.disarm()
    assert security.alarm_cause is None
    security.arm()
    assert security.alarm_cause is None
    security.handle_event("CAMERA_OBSTRUCTED")
    assert security.alarm_cause == "CAMERA_OBSTRUCTED"


def test_input_while_siren_active_is_followup_without_new_alarm():
    now = [0.0]
    security, fake = _armed(lambda: now[0])
    security.handle_event("MOTION_DETECTED")
    assert security.handle_event("INPUT_DETECTED") is True
    assert security.last_event_followup is True
    assert security.pin_deadline is None
    now[0] = 100.0
    assert security.check_pin_timeout() is False
    assert security.alarm_cause == "MOTION_DETECTED"
    assert fake.start_count == 1


def test_pin_timeout_ignored_when_siren_started_after_input():
    now = [0.0]
    security, fake = _armed(lambda: now[0])
    assert security.handle_event("INPUT_DETECTED") is True
    security.handle_event("USB_DISCONNECTED")
    now[0] = 100.0
    assert security.check_pin_timeout() is False
    assert security.alarm_cause == "USB_DISCONNECTED"
    assert fake.start_count == 1


def test_input_then_pin_timeout_flow_unchanged():
    now = [0.0]
    security, fake = _armed(lambda: now[0])
    assert security.handle_event("INPUT_DETECTED") is True
    assert security.alarm_cause is None
    assert security.check_pin_timeout() is False
    now[0] = 10.0
    assert security.check_pin_timeout() is True
    assert security.alarm_cause == "PIN_TIMEOUT"
    assert fake.start_count == 1


def test_fault_alarm_sets_cause_once():
    security, fake = _armed()
    security.start_fault_alarm("ALL_SENSORS_FAILED")
    security.handle_event("USB_CONNECTED")
    assert security.alarm_cause == "ALL_SENSORS_FAILED"


class DyingAlarm(FakeAlarmManager):

    def __init__(self):
        super().__init__()
        self.alarm_active = False
        self.fail = False

    def start_alarm(self):
        self.start_count += 1
        if self.fail:
            raise RuntimeError("ses yok")
        self.alarm_active = True


def test_input_flow_returns_when_siren_died():
    now = [0.0]
    fake = DyingAlarm()
    security = SecurityManager(fake, alarm_starter=lambda cause: fake.start_alarm(), clock=lambda: now[0])
    security.arm()
    security.handle_event("MOTION_DETECTED")
    fake.alarm_active = False
    assert security.handle_event("INPUT_DETECTED") is True
    assert security.pin_deadline is not None
    now[0] = 10.0
    assert security.check_pin_timeout() is True
    assert security.alarm_cause == "MOTION_DETECTED"
    assert fake.start_count == 2


def test_cause_recorded_even_if_start_fails_and_retry():
    fake = DyingAlarm()
    fake.fail = True
    security = SecurityManager(fake, alarm_starter=lambda cause: fake.start_alarm())
    security.arm()
    try:
        security.handle_event("USB_CONNECTED")
    except RuntimeError:
        pass
    assert security.alarm_cause == "USB_CONNECTED"
    fake.fail = False
    security.retry_alarm()
    assert fake.alarm_active is True
    count = fake.start_count
    security.retry_alarm()
    assert fake.start_count == count


def test_manager_without_alarm_active_is_not_treated_as_active():
    class Bare:
        def start_alarm(self):
            pass

        def stop_alarm(self):
            pass

    security = SecurityManager(Bare(), alarm_starter=lambda cause: None)
    security.arm()
    security.handle_event("MOTION_DETECTED")
    assert security.handle_event("INPUT_DETECTED") is True
