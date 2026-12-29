import time
from types import SimpleNamespace

from oblique.core import profiler


def test_a_section_counts_only_its_own_time(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(time, "perf_counter", lambda: clock[0])

    def take(ms: float) -> None:
        clock[0] += ms / 1000.0

    ctx = SimpleNamespace(info={"GL_RENDERER": "llvmpipe"}, finish=lambda: None)
    run = profiler.Profiler(ctx, SimpleNamespace(stats=SimpleNamespace(bytes=0)))
    run.enable()
    with run.frame():
        with profiler.cpu("uniforms"):
            take(1)
            with profiler.cpu("audio"):
                take(2)
            with profiler.gpu("BarrelDistortionModule", 7, "main", 4, 4):
                take(4)
        for uid in (9, 8):
            with profiler.gpu("MITParticles", uid, "main", 4, 4):
                take(uid)

    result = run.snapshot()
    assert result["cpu"] == {"tick": 0.0, "uniforms": 1.0, "audio": 2.0, "present": 0.0}
    # Instances of one class are numbered in the order they were made, whatever order they draw in.
    assert [(row["module"], row["gpu_ms"]) for row in result["passes"]] == [
        ("mit_particles_2", 9.0),
        ("mit_particles", 8.0),
        ("barrel_distortion", 4.0),
    ]
    assert result["frame_ms"]["p50"] == 24.0
    with profiler.cpu("tick"):  # outside a profiled frame nothing is counted
        take(5)
    assert run.snapshot()["cpu"]["tick"] == 0.0
