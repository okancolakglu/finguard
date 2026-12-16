import asyncio

from app.services.health import ComponentStatus, HealthService


async def _ok() -> None:
    return None


async def _fail() -> None:
    msg = "connection refused"
    raise ConnectionError(msg)


async def _hang() -> None:
    await asyncio.sleep(10)


async def test_ready_when_all_probes_succeed() -> None:
    service = HealthService(probes={"database": _ok, "redis": _ok}, timeout_seconds=1)

    report = await service.check_readiness()

    assert report.is_ready
    assert report.components == {"database": ComponentStatus.UP, "redis": ComponentStatus.UP}


async def test_failing_probe_marks_component_down() -> None:
    service = HealthService(probes={"database": _ok, "redis": _fail}, timeout_seconds=1)

    report = await service.check_readiness()

    assert not report.is_ready
    assert report.components["redis"] is ComponentStatus.DOWN
    assert report.components["database"] is ComponentStatus.UP


async def test_hanging_probe_is_bounded_by_timeout() -> None:
    service = HealthService(probes={"database": _hang}, timeout_seconds=0.05)

    async with asyncio.timeout(1):
        report = await service.check_readiness()

    assert report.components["database"] is ComponentStatus.DOWN
