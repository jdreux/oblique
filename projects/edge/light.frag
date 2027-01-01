#version 330 core
/*
light.frag
One slanted line through the frame, as numbers that other modules read. p.x runs along it, far is how far a place
lies on its lit side, both in frame heights. Light and distance are the same on both sides, as MatteModule cuts one off.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform int u_draw;        // 0 light, 1 far, 2 side
uniform float u_angle;     // radians
uniform float u_offset;
uniform float u_reach;
uniform float u_length;
uniform float u_level;

void main() {
    vec2 p = (gl_FragCoord.xy - 0.5 * u_resolution) / u_resolution.y;
    vec2 along = vec2(cos(u_angle), sin(u_angle)), lit = vec2(along.y, -along.x);
    float far = dot(p, lit) - u_offset, x = dot(p, along);
    float v;
    if (u_draw == 1) v = abs(far);
    else if (u_draw == 2) v = clamp(0.21404 + far / 0.4, 0.0, 1.0);  // looks like 0.5 on the line, where a matte cuts
    else v = u_level * exp(-abs(far) / u_reach) * exp(-x * x / (u_length * u_length));
    fragColor = vec4(vec3(v), 1.0);
}
