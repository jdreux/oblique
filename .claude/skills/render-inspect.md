---
description: "Render a patch headless, show the picture and report its metrics. Usage: /render-inspect <patch> [--t 1.0] [--width 800] [--height 600]"
user-invocable: true
---

# /render-inspect

Look at one frame of a patch. Defaults: `--t 1.0 --width 800 --height 600`.

From the repository root:

```bash
oblique render <patch> --t <t> --width <width> --height <height> --json
```

`<patch>` is `package.module`, `package.module:function` or the path of a `.py` file. The JSON has
`result.path` (the PNG) and `result.metrics`. Open the PNG and look at it. Then report briefly what
it shows and `mean_brightness`, `clipped_ratio`, `mean_saturation`, `edge_density`, `is_blank` and
`is_saturated`. Pass through any error: it has a code, file, line and hint.

For a module rather than a patch, `oblique describe <Name>` gives its inputs, ranges and catalogue
picture. To see a patch over time use `oblique sheet <patch>`, and for whether it is sound
`oblique check <patch>`. The whole workflow is in [docs/agent-guide.md](../../docs/agent-guide.md).
