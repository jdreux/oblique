// Drawing by the pixel, for modules whose edges must be exact. A shader that includes this has the uniforms
// u_resolution and u_frame, and draws in drawn(at), where at is a unit of the frame from its lower left corner.
// u_frame comes from frame_units() in modules/core/units.py: a unit is 1 pixel, 2 at 4K. In a small frame several
// units share a pixel, which shows their mean, as the large picture would when scaled down.

vec3 drawn(ivec2 at);

void main() {
    vec2 per_pixel = vec2(u_frame) / u_resolution;
    int n = clamp(int(ceil(per_pixel.y - 0.01)), 1, 8);
    vec3 sum = vec3(0.0);
    for (int j = 0; j < n; j++)
        for (int i = 0; i < n; i++)
            sum += drawn(ivec2((floor(gl_FragCoord.xy) + (vec2(i, j) + 0.5) / float(n)) * per_pixel));
    fragColor = vec4(sum / float(n * n), 1.0);
}
