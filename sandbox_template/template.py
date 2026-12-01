"""E2B sandbox template with Claude Code installed globally as `claude`.

From https://e2b.dev/docs/template/examples/claude-code
"""

from e2b import Template

template = (
    Template()
    .from_node_image("24")
    .apt_install(["curl", "git", "ripgrep"])
    # Claude Code will be available globally as "claude"
    .npm_install("@anthropic-ai/claude-code@latest", g=True)
)
