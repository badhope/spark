from __future__ import annotations

from spark.web.remote import DevicePairing, PairingError


def test_pair_code_one_time_and_token_expiry() -> None:
    now = [1000.0]
    pairing = DevicePairing(clock=lambda: now[0], code_ttl=300, device_ttl=3600)
    code = pairing.new_code()["code"]
    claim = pairing.claim(code, "phone")
    assert claim["token"]
    assert claim["device"]["name"] == "phone"
    assert pairing.verify(claim["token"]) is not None
    with __import__("pytest").raises(PairingError):
        pairing.claim(code, "again")
    now[0] += 3601
    assert pairing.verify(claim["token"]) is None
    assert pairing.devices() == []


def test_revoke_and_rate_limit() -> None:
    import pytest

    now = [1000.0]
    pairing = DevicePairing(clock=lambda: now[0], code_ttl=300)
    code = pairing.new_code()["code"]
    claim = pairing.claim(code, "tablet", client="1.2.3.4")
    assert pairing.revoke(claim["device"]["id"]) is True
    assert pairing.verify(claim["token"]) is None
    for _ in range(12):
        with pytest.raises(PairingError):
            pairing.claim("000000", "spam", client="1.2.3.4")


def test_expired_code_is_rejected() -> None:
    import pytest

    now = [1000.0]
    pairing = DevicePairing(clock=lambda: now[0], code_ttl=60)
    code = pairing.new_code()["code"]
    now[0] += 61
    with pytest.raises(PairingError, match="expired"):
        pairing.claim(code, "late")


def test_devices_survive_process_restart(tmp_path) -> None:
    """A deploy restarts the process; the phone must not have to re-pair."""
    now = [1000.0]
    path = tmp_path / "devices.json"
    first = DevicePairing(clock=lambda: now[0], device_ttl=7 * 24 * 3600, path=path)
    token = first.claim(first.new_code()["code"], "phone")["token"]

    restarted = DevicePairing(clock=lambda: now[0], device_ttl=7 * 24 * 3600, path=path)
    assert restarted.verify(token) is not None
    assert path.exists()
    assert path.stat().st_mode & 0o777 == 0o600
    assert token not in path.read_text(encoding="utf-8")


def test_persisted_admin_grant_is_single_use(tmp_path) -> None:
    import pytest

    now = [1000.0]
    path = tmp_path / "devices.json"
    first = DevicePairing(clock=lambda: now[0], path=path)
    token = first.claim(first.new_code()["code"], "phone")["token"]
    device_id = first.device_for_token(token)["id"]
    first.grant_admin(device_id)

    restarted = DevicePairing(clock=lambda: now[0], path=path)
    restarted.verify(token)
    scope = restarted.admin_scope(token)
    assert scope is not None and scope["scope"] == "device"
    assert scope["admin_used"] is True
    with pytest.raises(PairingError):
        restarted.grant_admin(device_id)


def test_expired_devices_are_pruned_on_load(tmp_path) -> None:
    now = [1000.0]
    path = tmp_path / "devices.json"
    first = DevicePairing(clock=lambda: now[0], device_ttl=600, path=path)
    token = first.claim(first.new_code()["code"], "old")["token"]
    now[0] += 601

    restarted = DevicePairing(clock=lambda: now[0], device_ttl=600, path=path)
    assert restarted.verify(token) is None
    assert restarted.devices() == []
