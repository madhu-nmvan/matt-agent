"""E2B sandbox template with Claude Code installed globally as `claude`, plus git and the GitHub CLI.

From https://e2b.dev/docs/template/examples/claude-code
"""

from e2b import Template

template = (
    Template()
    .from_node_image("24")
    .apt_install(["curl", "git", "ripgrep"])
    # GitHub CLI from GitHub's own apt repo (https://github.com/cli/cli/blob/trunk/docs/install_linux.md);
    # Debian's own `gh` package is years behind.
    .run_cmd(
        "install -d -m 755 /etc/apt/keyrings"
        " && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg"
        " -o /etc/apt/keyrings/githubcli-archive-keyring.gpg"
        " && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg"
        ' && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg]'
        ' https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list'
        " && apt-get update && apt-get install -y gh",
        user="root",
    )
    # Claude Code will be available globally as "claude"
    .npm_install("@anthropic-ai/claude-code@latest", g=True)
)
