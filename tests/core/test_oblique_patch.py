from oblique.core.oblique_patch import ObliquePatch


def test_tick_returns_callback_result():
    def callback(t: float):
        return f"module_{t}"

    patch = ObliquePatch(callback)
    assert patch.tick(1.0) == "module_1.0"
    assert patch.audio_output is None
