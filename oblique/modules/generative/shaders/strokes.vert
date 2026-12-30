#version 330 core
/*
strokes.vert
Places one quad around each stroke. Lengths are frame heights from the middle of the frame.
*/
uniform sampler2D u_strokes;  // two texels a stroke: end and width, end and light
uniform vec2 u_resolution;
uniform float u_intensity;
uniform float u_distance;     // 0 is flat
uniform vec2 u_angles;        // orbit and tilt
uniform float u_lens;
uniform float u_haze;
uniform float u_nearest;      // depth of the nearest part a figure of this size can have
uniform vec2 u_center;

out vec2 v_at;
flat out vec2 v_a;
flat out vec2 v_b;
flat out vec2 v_radius;       // at either end
flat out vec2 v_light;

// xy on screen, z the size of a length of 1 there, w the light left by the haze
vec4 project(vec3 p) {
    float co = cos(u_angles.x), so = sin(u_angles.x), ct = cos(u_angles.y), st = sin(u_angles.y);
    p.xz = vec2(co * p.x + so * p.z, -so * p.x + co * p.z);
    p.yz = vec2(ct * p.y - st * p.z, st * p.y + ct * p.z);
    if (u_distance <= 0.0) return vec4(p.xy + u_center, 1.0, 1.0);
    float depth = max(u_distance - p.z, 0.05);
    return vec4(p.xy * u_lens / depth + u_center, u_distance / depth, exp(-u_haze * max(depth - u_nearest, 0.0)));
}

vec3 rotated(vec3 p) {
    float co = cos(u_angles.x), so = sin(u_angles.x), ct = cos(u_angles.y), st = sin(u_angles.y);
    float z = -so * p.x + co * p.z;
    return vec3(0.0, 0.0, st * p.y + ct * z);
}

void main() {
    vec4 from = texelFetch(u_strokes, ivec2(0, gl_InstanceID), 0);
    vec4 to = texelFetch(u_strokes, ivec2(1, gl_InstanceID), 0);
    vec3 p0 = from.xyz, p1 = to.xyz;
    if (u_distance > 0.0) {
        // Cut off what lies behind the camera, or its picture would turn over
        float limit = u_distance - 0.1, z0 = rotated(p0).z, z1 = rotated(p1).z;
        if (z0 > limit && z1 > limit) {
            gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
            return;
        }
        if (z0 > limit) p0 = mix(p1, p0, (limit - z1) / (z0 - z1));
        else if (z1 > limit) p1 = mix(p0, p1, (limit - z0) / (z1 - z0));
    }
    vec4 a = project(p0), b = project(p1);
    float px = 1.0 / u_resolution.y;
    v_a = a.xy;
    v_b = b.xy;
    v_radius = 0.5 * from.w / 900.0 * vec2(a.z, b.z);
    v_light = to.w * u_intensity * vec2(a.w, b.w);

    float far = length(b.xy - a.xy);
    vec2 along = far > 1e-6 ? (b.xy - a.xy) / far : vec2(1.0, 0.0);
    vec2 across = vec2(-along.y, along.x);
    float reach = max(v_radius.x, v_radius.y) + 1.5 * px;
    float end = (gl_VertexID & 1) == 0 ? -reach : far + reach;
    float side = (gl_VertexID & 2) == 0 ? -reach : reach;
    v_at = a.xy + along * end + across * side;
    gl_Position = vec4(v_at * 2.0 * vec2(u_resolution.y / u_resolution.x, 1.0), 0.0, 1.0);
}
