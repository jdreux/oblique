"""The patch that modules with a texture input are shown on: a test card with moving shapes."""

from oblique import BaseAVModule, BaseAVParams, ObliquePatch


class CatalogSource(BaseAVModule[BaseAVParams, dict]):
    """The test card, or with ``variant=1`` the backdrop for a second texture input."""

    frag_shader_path = "assets/catalog_source.frag"

    def __init__(self, params: BaseAVParams, variant: int = 0) -> None:
        super().__init__(params)
        self.variant = variant

    def prepare_uniforms(self, t: float) -> dict:
        return {"u_resolution": self._resolve_resolution(), "u_time": t, "u_variant": self.variant}


def oblique_patch(width: int, height: int) -> ObliquePatch:
    """Build the test card."""
    source = CatalogSource(BaseAVParams(width=width, height=height))
    return ObliquePatch(tick_callback=lambda t: source)
