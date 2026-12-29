from dataclasses import dataclass

from oblique.core.frame import current_frame, frame_serial, unframed_context
from oblique.core.params import param
from oblique.core.registry import oblique_module
from oblique.modules.core.base_av_module import (
    BaseAVModule,
    BaseAVParams,
    ParamFloat,
    ParamInt,
    TexturePass,
    Uniforms,
)

_MAX_STEP = 0.05  # longest simulation step, in seconds


@dataclass
class MITParticlesParams(BaseAVParams):
    """Parameters for the MIT Particles module.

    The render pass visits every particle for every pixel, so its cost grows with both.
    """

    num_particles: ParamInt = param(
        200, min=1, max=2000, doc="Number of simulated particles (higher values increase GPU cost)."
    )
    circle_radius: ParamFloat = param(
        200.0, min=1.0, max=4000.0, doc="Radius of the orbit, in pixels of a frame 900 high."
    )
    gravity_strength: ParamFloat = param(
        6.0, min=0.0, max=50.0, doc="Radial spring force pulling particles toward the orbit."
    )
    swirl_strength: ParamFloat = param(
        140.0, min=0.0, max=800.0, doc="Tangential swirl acceleration applied to particles."
    )
    noise_strength: ParamFloat = param(
        20.0, min=0.0, max=400.0, doc="Random acceleration noise injected into particle motion."
    )
    particle_size: ParamFloat = param(3.0, min=0.1, max=24.0, doc="Size of a particle, in pixels of a frame 900 high.")


class MITParticlesUniforms(Uniforms, total=True):
    u_state: TexturePass
    u_num_particles: int
    u_tex_size: tuple[int, int]
    u_point_size_px: float
    u_size_speed_scale: float
    u_softness: float
    u_exposure: float


@oblique_module(
    category="audio_reactive",
    description="A ring of orbiting white particles, simulated on the GPU. Drive its values from audio.",
    tags=["particle", "geometric", "minimal", "flowing", "monochrome"],
    cost_hint="high",
    example=("ring = MITParticlesModule(MITParticlesParams(width=width, height=height, circle_radius=250.0))"),
    output="linear",
)
class MITParticlesModule(BaseAVModule[MITParticlesParams, MITParticlesUniforms]):
    """White particles that circle a ring. Their positions and velocities live in a float texture
    that a ping-pong pass advances by the time between frames; the second pass draws them.
    """

    metadata = {
        "name": "MITParticlesModule",
        "description": "Renders a cloud of white particles that gravitate toward and circulate along a circle.",
        "parameters": {
            "num_particles": "int",
            "circle_radius": "float",
            "gravity_strength": "float",
            "swirl_strength": "float",
            "noise_strength": "float",
            "particle_size": "float",
        },
    }
    frag_shader_path = "modules/audio_reactive/shaders/mit-particles.frag"

    def __init__(self, params: MITParticlesParams):
        super().__init__(params)
        # Positions and velocities, in pixels of a frame 900 high. 16 bits would round them to whole pixels.
        self.particle_state_texture = TexturePass(
            frag_shader_path="modules/audio_reactive/shaders/mit-particles-state.frag",
            ping_pong=True,
            previous_uniform_name="u_state_prev",
            format="rgba32f",
        )

    def _compute_state_grid(self, num_particles: int) -> tuple[int, int]:
        """Compute a near-square grid size that can contain num_particles texels."""
        if num_particles <= 0:
            return (1, 1)
        import math

        w = int(math.ceil(math.sqrt(num_particles)))
        h = int(math.ceil(num_particles / w))
        return (w, h)

    def prepare_uniforms(self, t: float) -> MITParticlesUniforms:
        """
        Return uniforms for rendering.

        Args:
            t (float): Current time in seconds

        Returns:
            Uniforms: Uniform values to pass to the shader
        """
        width, height = self._resolve_resolution()

        # Resolve dynamic parameters
        num_particles = self.value("num_particles")
        tex_w, tex_h = self._compute_state_grid(num_particles)
        # The simulation runs on a frame 900 high, so that the cloud is the same at any size
        center = (450.0 * width / height, 450.0)
        radius = self.value("circle_radius")
        gravity = self.value("gravity_strength")
        swirl = self.value("swirl_strength")
        noise = self.value("noise_strength")

        # Keep the state texture sized to the particle grid, not the framebuffer
        self.particle_state_texture.width = tex_w
        self.particle_state_texture.height = tex_h

        # One simulation step covers the time since the previous frame, so that the cloud moves
        # as fast at any frame rate. The cap keeps a stalled live frame from flinging it apart.
        frame = current_frame() if frame_serial() is not None else unframed_context()
        dt = min(frame.dt, _MAX_STEP)

        # Update per-frame uniforms for the state pass (these override static defaults)
        self.particle_state_texture.uniforms.update(
            {
                "u_tex_size": (tex_w, tex_h),
                "u_num_particles": num_particles,
                "u_center": center,
                "u_radius": radius,
                "u_dt": dt,
                "u_time": t,
                "u_audio": radius,
                "u_gravity_strength": gravity,
                "u_swirl_strength": swirl,
                "u_noise_strength": noise,
            }
        )

        return MITParticlesUniforms(
            u_resolution=(width, height),
            u_num_particles=num_particles,
            u_state=self.particle_state_texture,
            u_tex_size=(tex_w, tex_h),
            u_point_size_px=float(self.value("particle_size")),
            u_size_speed_scale=1.0,
            u_softness=1.0,
            u_exposure=1.0,
        )
