#version 330 core
// Adds the current input to what is left of the frames before it.
uniform sampler2D u_feedback_texture;  // the frame before
uniform sampler2D u_input_texture;
uniform float u_decay;      // share of the trail that is left
uniform float u_gain;       // weight of the input, 1 at 60 fps
uniform float u_floor;      // taken off the trail, so it reaches black
uniform vec2 u_direction;   // drift of the trail in this frame, in UV

in vec2 v_uv;
out vec4 fragColor;

void main() {
    vec4 current = max(texture(u_input_texture, v_uv), 0.0);
    vec4 trail = max(texture(u_feedback_texture, v_uv - u_direction) * u_decay - u_floor, 0.0);

    // Trails add up to white at most. Light above 1 in the input or already in a trail is kept.
    vec4 most = max(max(current, trail), vec4(1.0, 1.0, 1.0, 0.0));
    vec4 sum = min(current * u_gain + trail, most);
    fragColor = vec4(sum.rgb, min(sum.a, 1.0));
}
